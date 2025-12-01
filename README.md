# Web2JSON Service

A powerful service that converts any website (from root to all levels) into JSON format. Recursively crawls all available pages and extracts both text content and images.

## Features

- ✅ **Recursive Crawling**: Crawls all levels of a website, not just the root
- ✅ **Text Extraction**: Extracts all text content from web pages
- ✅ **Image Extraction**: Extracts images with metadata (src, alt, title, dimensions)
- ✅ **Depth Control**: Optional maximum depth limit for crawling
- ✅ **Domain Filtering**: Option to crawl only same-domain links or allow cross-domain
- ✅ **Rate Limiting**: Configurable delay between requests to be respectful
- ✅ **JSON Output**: Clean, structured JSON format

## Installation

1. Install Python 3.7 or higher
2. Install dependencies:

```bash
pip install -r requirements.txt
```

## Usage

### Basic Usage

Crawl a website and save to JSON:

```bash
python web2json.py https://example.com
```

### Advanced Options

```bash
# Specify output file
python web2json.py https://example.com -o my_output.json

# Limit crawling depth
python web2json.py https://example.com -d 3

# Adjust request delay (seconds)
python web2json.py https://example.com --delay 1.0

# Allow cross-domain crawling
python web2json.py https://example.com --cross-domain

# Skip image extraction
python web2json.py https://example.com --no-images
```

### Command Line Arguments

- `url`: Starting URL to crawl (required)
- `-o, --output`: Output JSON file path (default: `output.json`)
- `-d, --depth`: Maximum depth to crawl (default: unlimited)
- `--delay`: Delay between requests in seconds (default: 0.5)
- `--cross-domain`: Allow crawling cross-domain links (default: same domain only)
- `--no-images`: Skip image extraction (default: images included)

## JSON Output Format

The service generates a JSON file with the following structure:

```json
{
  "base_url": "https://example.com",
  "total_pages": 10,
  "pages": [
    {
      "url": "https://example.com",
      "title": "Example Domain",
      "text": "Full text content of the page...",
      "images": [
        {
          "src": "https://example.com/image.jpg",
          "alt": "Image description",
          "title": "Image title",
          "width": "800",
          "height": "600"
        }
      ],
      "links": [
        "https://example.com/page1",
        "https://example.com/page2"
      ]
    }
  ]
}
```

## Examples

### Example 1: Crawl a simple website

```bash
python web2json.py https://example.com -o example.json
```

### Example 2: Crawl with depth limit

```bash
python web2json.py https://example.com -d 2 -o shallow_crawl.json
```

### Example 3: Fast crawling (lower delay)

```bash
python web2json.py https://example.com --delay 0.1 -o fast_crawl.json
```

## Important Notes

- **Respect robots.txt**: This tool doesn't automatically respect robots.txt. Please use responsibly and check website terms of service.
- **Rate Limiting**: The default delay is 0.5 seconds. Adjust based on the website's capacity and your needs.
- **Memory Usage**: Large websites may consume significant memory. Consider using depth limits for very large sites.
- **Legal Compliance**: Ensure you have permission to crawl websites and comply with their terms of service.

## Error Handling

The service handles:
- Network errors gracefully
- Invalid URLs
- Non-HTML content (skips automatically)
- Redirects
- Timeouts

## License

This project is provided as-is for educational and legitimate use cases.

