#!/usr/bin/env python3
"""
SPA2Swagger - Extract API endpoints from Single Page Applications
and generate Swagger/OpenAPI documentation.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple, Optional
from urllib.parse import urljoin, urlparse
import requests
import urllib3
from bs4 import BeautifulSoup

# Disable SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


class SPAExtractor:
    """Extracts JavaScript files and API endpoints from a SPA."""
    
    def __init__(self, base_url: str, output_dir: str = "output"):
        self.base_url = base_url.rstrip('/')
        self.parsed_base = urlparse(base_url)
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(exist_ok=True)
        self.js_files: List[Dict] = []
        self.endpoints: Set[Tuple[str, str, str]] = set()  # (method, path, description)
        
    def fetch_html(self) -> str:
        """Fetch the main HTML page."""
        print(f"Fetching HTML from {self.base_url}...")
        try:
            response = requests.get(self.base_url, timeout=30, verify=False)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            print(f"Error fetching HTML: {e}", file=sys.stderr)
            sys.exit(1)
    
    def extract_js_files(self, html: str) -> List[str]:
        """Extract all JavaScript file URLs from HTML."""
        soup = BeautifulSoup(html, 'html.parser')
        js_urls = []
        
        # Find script tags with src attributes
        for script in soup.find_all('script', src=True):
            src = script.get('src')
            if src:
                full_url = urljoin(self.base_url, src)
                js_urls.append(full_url)
        
        # Also check for inline scripts that might import modules
        for script in soup.find_all('script'):
            if script.string:
                # Look for dynamic imports or module references
                import_matches = re.findall(r"import\(['\"]([^'\"]+)['\"]\)", script.string)
                for match in import_matches:
                    full_url = urljoin(self.base_url, match)
                    js_urls.append(full_url)
        
        return list(set(js_urls))  # Remove duplicates
    
    def download_js_file(self, url: str) -> Optional[str]:
        """Download a JavaScript file."""
        try:
            print(f"  Downloading {url}...")
            response = requests.get(url, timeout=30, verify=False)
            response.raise_for_status()
            return response.text
        except requests.RequestException as e:
            print(f"  Warning: Could not download {url}: {e}", file=sys.stderr)
            return None
    
    def check_source_map(self, js_url: str, js_content: str) -> Optional[str]:
        """Check for source map file and download it if available."""
        # Check for sourceMappingURL comment
        source_map_match = re.search(r'//# sourceMappingURL=([^\s]+)', js_content)
        if not source_map_match:
            source_map_match = re.search(r'/\*# sourceMappingURL=([^\s]+) \*/', js_content)
        
        if source_map_match:
            map_url = source_map_match.group(1)
            full_map_url = urljoin(js_url, map_url)
            print(f"  Found source map: {full_map_url}")
            return self.download_js_file(full_map_url)
        return None
    
    def extract_endpoints_from_js(self, js_content: str, source_map: Optional[str] = None) -> Set[Tuple[str, str, str]]:
        """Extract API endpoints from JavaScript code."""
        endpoints = set()
        
        # Use source map if available for better parsing
        # Note: For now we use the JS content directly. Source map parsing would require
        # parsing the source map JSON and extracting original sources, which is more complex.
        content_to_parse = js_content
        
        # Pattern 1: fetch() calls
        # Match fetch with method in options object
        fetch_method_pattern = r'fetch\s*\(\s*["\']([^"\']+)["\'][^,]*,\s*\{[^}]*method\s*:\s*["\'](\w+)["\']'
        # Match fetch with method as first param (less common)
        fetch_method_first_pattern = r'fetch\s*\(\s*["\']([^"\']+)["\']\s*,\s*["\'](\w+)["\']'
        # Match simple fetch (defaults to GET)
        fetch_pattern = r'fetch\s*\(\s*["\']([^"\']+)["\']'
        # Match template literals in fetch
        fetch_template_pattern = r'fetch\s*\(\s*`([^`]+)`'
        
        for match in re.finditer(fetch_method_pattern, content_to_parse, re.IGNORECASE | re.DOTALL):
            url = match.group(1)
            method = match.group(2).upper()
            if self.is_api_url(url):
                endpoints.add((method, self.normalize_path(url), f"Found in fetch call"))
        
        for match in re.finditer(fetch_method_first_pattern, content_to_parse, re.IGNORECASE):
            url = match.group(1)
            method = match.group(2).upper()
            if self.is_api_url(url):
                endpoints.add((method, self.normalize_path(url), f"Found in fetch call"))
        
        for match in re.finditer(fetch_template_pattern, content_to_parse, re.IGNORECASE):
            url = match.group(1).strip()
            # Extract base URL from template (before any ${})
            if '${' in url:
                url = url.split('${')[0].rstrip('/')
            if self.is_api_url(url):
                endpoints.add(("GET", self.normalize_path(url), f"Found in fetch call (template)"))
        
        for match in re.finditer(fetch_pattern, content_to_parse, re.IGNORECASE):
            url = match.group(1)
            if self.is_api_url(url):
                endpoints.add(("GET", self.normalize_path(url), f"Found in fetch call"))
        
        # Pattern 2: axios calls
        axios_patterns = [
            (r'axios\.(get|post|put|delete|patch)\s*\(\s*["\']([^"\']+)["\']', 1, 2),
            (r'axios\s*\(\s*\{[^}]*url\s*:\s*["\']([^"\']+)["\'][^}]*method\s*:\s*["\'](\w+)["\']', 2, 1),
        ]
        
        for pattern, method_idx, url_idx in axios_patterns:
            for match in re.finditer(pattern, content_to_parse, re.IGNORECASE):
                method = match.group(method_idx).upper() if method_idx == 1 else match.group(method_idx).upper()
                url = match.group(url_idx)
                if self.is_api_url(url):
                    endpoints.add((method, self.normalize_path(url), f"Found in axios call"))
        
        # Pattern 3: XMLHttpRequest
        xhr_pattern = r'\.open\s*\(\s*["\'](\w+)["\']\s*,\s*["\']([^"\']+)["\']'
        for match in re.finditer(xhr_pattern, content_to_parse, re.IGNORECASE):
            method = match.group(1).upper()
            url = match.group(2)
            if self.is_api_url(url):
                endpoints.add((method, self.normalize_path(url), f"Found in XMLHttpRequest"))
        
        # Pattern 4: $.ajax (jQuery)
        jquery_pattern = r'\$\.ajax\s*\(\s*\{[^}]*url\s*:\s*["\']([^"\']+)["\'][^}]*type\s*:\s*["\'](\w+)["\']'
        for match in re.finditer(jquery_pattern, content_to_parse, re.IGNORECASE):
            url = match.group(1)
            method = match.group(2).upper()
            if self.is_api_url(url):
                endpoints.add((method, self.normalize_path(url), f"Found in jQuery ajax call"))
        
        # Pattern 5: API route definitions (common in frameworks)
        route_patterns = [
            (r'\.(get|post|put|delete|patch)\s*\(\s*["\']([^"\']+)["\']', 1, 2),  # Express.js style
            (r'router\.(get|post|put|delete|patch)\s*\(\s*["\']([^"\']+)["\']', 1, 2),
        ]
        
        for pattern, method_idx, path_idx in route_patterns:
            for match in re.finditer(pattern, content_to_parse, re.IGNORECASE):
                method = match.group(method_idx).upper()
                path = match.group(path_idx)
                endpoints.add((method, self.normalize_path(path), f"Found route definition"))
        
        return endpoints
    
    def is_api_url(self, url: str) -> bool:
        """Check if URL looks like an API endpoint."""
        # Skip data URLs, blob URLs, and relative paths that are clearly not APIs
        if url.startswith(('data:', 'blob:', 'javascript:', 'mailto:', 'tel:')):
            return False
        
        # Skip if it's clearly a static asset
        if any(url.endswith(ext) for ext in ['.js', '.css', '.png', '.jpg', '.jpeg', '.gif', '.svg', '.ico', '.woff', '.woff2', '.ttf']):
            return False
        
        # Check if it contains common API patterns
        api_patterns = ['/api/', '/v1/', '/v2/', '/rest/', '/graphql', '/endpoint']
        if any(pattern in url.lower() for pattern in api_patterns):
            return True
        
        # If it's a relative path or absolute path (not full URL), assume it might be an API
        parsed = urlparse(url)
        if not parsed.netloc or parsed.netloc == self.parsed_base.netloc:
            # Relative path - check if it doesn't look like a static file
            if not any(url.endswith(ext) for ext in ['.html', '.htm', '.json']):
                return True
        
        return False
    
    def normalize_path(self, url: str) -> str:
        """Normalize URL to a path, converting path parameters to OpenAPI format."""
        parsed = urlparse(url)
        if parsed.netloc and parsed.netloc != self.parsed_base.netloc:
            # External URL, return full path
            path = parsed.path + ('?' + parsed.query if parsed.query else '')
        else:
            # Relative or same-domain URL
            path = parsed.path if parsed.path else url
            # Remove query params for now (could be enhanced)
            if '?' in path:
                path = path.split('?')[0]
        
        # Convert common path parameter patterns to OpenAPI format
        # :id -> {id}
        path = re.sub(r':(\w+)', r'{\1}', path)
        # ${id} or ${variable} -> {variable}
        path = re.sub(r'\$\{(\w+)\}', r'{\1}', path)
        
        return path
    
    def process_spa(self):
        """Main processing function."""
        # Fetch HTML
        html = self.fetch_html()
        
        # Extract JS files
        js_urls = self.extract_js_files(html)
        print(f"\nFound {len(js_urls)} JavaScript files")
        
        # Download and process each JS file
        for js_url in js_urls:
            js_content = self.download_js_file(js_url)
            if not js_content:
                continue
            
            # Check for source map
            source_map = self.check_source_map(js_url, js_content)
            
            # Extract endpoints
            file_endpoints = self.extract_endpoints_from_js(js_content, source_map)
            self.endpoints.update(file_endpoints)
            
            # Save JS file
            filename = Path(urlparse(js_url).path).name or "inline.js"
            js_file_path = self.output_dir / filename
            with open(js_file_path, 'w', encoding='utf-8') as f:
                f.write(js_content)
            
            self.js_files.append({
                'url': js_url,
                'filename': filename,
                'endpoints_found': len(file_endpoints)
            })
        
        print(f"\nTotal unique endpoints found: {len(self.endpoints)}")
        return self.endpoints


class SwaggerGenerator:
    """Generates OpenAPI/Swagger specification from extracted endpoints."""
    
    def __init__(self, endpoints: Set[Tuple[str, str, str]], title: str = "API Documentation", version: str = "1.0.0"):
        self.endpoints = endpoints
        self.title = title
        self.version = version
    
    def extract_path_parameters(self, path: str) -> List[Dict]:
        """Extract path parameters from a path string."""
        parameters = []
        # Find all {param} patterns
        param_matches = re.findall(r'\{(\w+)\}', path)
        for param_name in param_matches:
            parameters.append({
                "name": param_name,
                "in": "path",
                "required": True,
                "schema": {
                    "type": "string"
                },
                "description": f"Path parameter: {param_name}"
            })
        return parameters
    
    def generate_openapi_spec(self) -> Dict:
        """Generate OpenAPI 3.0 specification."""
        paths = {}
        
        for method, path, description in self.endpoints:
            if path not in paths:
                paths[path] = {}
            
            # Normalize method to lowercase for OpenAPI
            method_lower = method.lower()
            
            operation = {
                "summary": f"{method} {path}",
                "description": description,
                "responses": {
                    "200": {
                        "description": "Successful response",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object"
                                }
                            }
                        }
                    },
                    "default": {
                        "description": "Error response",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object"
                                }
                            }
                        }
                    }
                }
            }
            
            # Extract and add path parameters
            path_params = self.extract_path_parameters(path)
            if path_params:
                operation["parameters"] = path_params
            
            # Add request body for POST, PUT, PATCH
            if method_lower in ['post', 'put', 'patch']:
                operation["requestBody"] = {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object"
                            }
                        }
                    }
                }
            
            paths[path][method_lower] = operation
        
        spec = {
            "openapi": "3.0.0",
            "info": {
                "title": self.title,
                "version": self.version,
                "description": "API documentation extracted from SPA JavaScript files"
            },
            "servers": [
                {
                    "url": "/",
                    "description": "API Server"
                }
            ],
            "paths": paths
        }
        
        return spec
    
    def save_spec(self, output_path: str):
        """Save OpenAPI spec to file."""
        spec = self.generate_openapi_spec()
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(spec, f, indent=2)
        print(f"\nOpenAPI spec saved to {output_path}")


def create_swagger_ui_html(spec_path: str, output_path: str):
    """Create an HTML file with embedded Swagger UI."""
    # Read the spec file
    with open(spec_path, 'r', encoding='utf-8') as f:
        spec_data = json.load(f)
    
    # Convert to JSON string for embedding in JavaScript
    spec_json = json.dumps(spec_data, indent=2)
    
    html_template = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>API Documentation</title>
    <link rel="stylesheet" type="text/css" href="https://unpkg.com/swagger-ui-dist@5.10.3/swagger-ui.css" />
    <style>
        html {{
            box-sizing: border-box;
            overflow: -moz-scrollbars-vertical;
            overflow-y: scroll;
        }}
        *, *:before, *:after {{
            box-sizing: inherit;
        }}
        body {{
            margin:0;
            background: #fafafa;
        }}
    </style>
</head>
<body>
    <div id="swagger-ui"></div>
    <script src="https://unpkg.com/swagger-ui-dist@5.10.3/swagger-ui-bundle.js"></script>
    <script src="https://unpkg.com/swagger-ui-dist@5.10.3/swagger-ui-standalone-preset.js"></script>
    <script>
        window.onload = function() {{
            const spec = {spec_json};
            const ui = SwaggerUIBundle({{
                spec: spec,
                dom_id: '#swagger-ui',
                deepLinking: true,
                presets: [
                    SwaggerUIBundle.presets.apis,
                    SwaggerUIStandalonePreset
                ],
                plugins: [
                    SwaggerUIBundle.plugins.DownloadUrl
                ],
                layout: "StandaloneLayout"
            }});
        }};
    </script>
</body>
</html>"""
    
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html_template)
    print(f"Swagger UI HTML saved to {output_path}")


def main():
    parser = argparse.ArgumentParser(
        description="Extract API endpoints from a SPA and generate Swagger documentation"
    )
    parser.add_argument('url', help='URL of the SPA to analyze')
    parser.add_argument('-o', '--output', default='output', help='Output directory (default: output)')
    parser.add_argument('--title', default='API Documentation', help='Title for the API documentation')
    parser.add_argument('--version', default='1.0.0', help='API version (default: 1.0.0)')
    parser.add_argument('--no-ui', action='store_true', help='Do not generate Swagger UI HTML file')
    
    args = parser.parse_args()
    
    # Extract endpoints
    extractor = SPAExtractor(args.url, args.output)
    endpoints = extractor.process_spa()
    
    if not endpoints:
        print("\nNo API endpoints found. Exiting.")
        sys.exit(1)
    
    # Generate OpenAPI spec
    generator = SwaggerGenerator(endpoints, args.title, args.version)
    spec_path = Path(args.output) / 'openapi.json'
    generator.save_spec(str(spec_path))
    
    # Generate Swagger UI HTML
    if not args.no_ui:
        ui_path = Path(args.output) / 'swagger-ui.html'
        create_swagger_ui_html(str(spec_path), str(ui_path))
        print(f"\nOpen {ui_path} in your browser to view the API documentation!")


if __name__ == '__main__':
    main()

