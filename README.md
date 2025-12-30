# SPA2Swagger

A tool that extracts API endpoints from Single Page Applications (SPAs) by analyzing JavaScript files and generates Swagger/OpenAPI documentation.

## Features

- 🔍 Automatically discovers and downloads all JavaScript files from a SPA
- 🗺️ Detects and parses source map files for better endpoint extraction
- 📡 Extracts API endpoints from various patterns:
  - `fetch()` calls
  - `axios` requests
  - `XMLHttpRequest` calls
  - jQuery `$.ajax()` calls
  - Route definitions (Express.js style)
- 📝 Generates OpenAPI 3.0 specification
- 🎨 Creates a ready-to-use Swagger UI HTML file

## Installation

### Install from source (development)

1. Clone this repository or download the files
2. Install dependencies:

```bash
pip install -r requirements.txt
```

### Install as a package

Install directly from the source directory:

```bash
pip install .
```

Or install with pipx (recommended for CLI tools):

```bash
pipx install .
```

Once installed, you can run the tool from anywhere using:

```bash
spa2swagger https://example.com
```

## Usage

Basic usage:

```bash
# If installed as a package
spa2swagger https://example.com

# If running from source
python spa2swagger.py https://example.com
```

This will:
1. Fetch the HTML from the provided URL
2. Extract all JavaScript files
3. Download and analyze each JavaScript file
4. Check for source map files
5. Extract API endpoints
6. Generate `openapi.json` and `swagger-ui.html` in the `output/` directory

### Command-line Options

```bash
spa2swagger <url> [options]

Options:
  -o, --output DIR    Output directory (default: output)
  --title TITLE       Title for the API documentation (default: "API Documentation")
  --version VERSION   API version (default: "1.0.0")
  --no-ui             Do not generate Swagger UI HTML file
  -h, --help          Show help message
```

### Examples

```bash
# Basic usage
spa2swagger https://my-spa.com

# Custom output directory and title
spa2swagger https://my-spa.com -o docs --title "My API"

# Generate only the OpenAPI spec (no HTML)
spa2swagger https://my-spa.com --no-ui
```

## How It Works

1. **HTML Parsing**: The tool fetches the main HTML page and uses BeautifulSoup to find all `<script>` tags with `src` attributes.

2. **JavaScript Download**: All discovered JavaScript files are downloaded and saved locally.

3. **Source Map Detection**: The tool checks for source map files (`.map`) referenced in JavaScript files via `sourceMappingURL` comments.

4. **Endpoint Extraction**: The tool uses regex patterns to identify API calls in JavaScript code:
   - HTTP methods (GET, POST, PUT, DELETE, PATCH)
   - API URLs and paths
   - Common patterns used by popular libraries

5. **OpenAPI Generation**: Extracted endpoints are converted into an OpenAPI 3.0 specification with:
   - Path definitions
   - HTTP methods
   - Response schemas
   - Request bodies (for POST, PUT, PATCH)

6. **Swagger UI**: A standalone HTML file is generated that includes Swagger UI for interactive API documentation.

## Output Files

- `openapi.json`: OpenAPI 3.0 specification file
- `swagger-ui.html`: Standalone HTML file with embedded Swagger UI
- `*.js`: Downloaded JavaScript files (for reference)

## Limitations

- The tool uses regex patterns, so it may not catch all endpoint patterns
- Some minified or obfuscated code may be harder to parse
- Dynamic endpoint construction may not be fully captured
- Query parameters are currently not extracted (paths are normalized)

## Contributing

Contributions are welcome! Please feel free to submit issues or pull requests.

## License

MIT License

