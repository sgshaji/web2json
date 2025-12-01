"""
Web2JSON Service - Converts any website into JSON format
Recursively crawls all levels of a website and extracts text and images
"""

import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse, urlunparse
import json
import time
from typing import Set, Dict, List, Optional
from collections import deque
import argparse
import sys
import os
import re


class Web2JSONCrawler:
    def __init__(self, base_url: str, max_depth: int = None, delay: float = 0.5, 
                 same_domain_only: bool = True, include_images: bool = True,
                 use_browser: bool = False, wait_time: int = 3):
        """
        Initialize the web crawler
        
        Args:
            base_url: Starting URL to crawl
            max_depth: Maximum depth to crawl (None = unlimited)
            delay: Delay between requests in seconds
            same_domain_only: Only crawl links within the same domain
            include_images: Whether to extract images
            use_browser: Use headless browser for JavaScript rendering (requires playwright)
            wait_time: Time to wait for page to load when using browser (seconds)
        """
        self.base_url = base_url.rstrip('/')
        self.parsed_base_url = urlparse(base_url)
        self.base_domain = f"{self.parsed_base_url.scheme}://{self.parsed_base_url.netloc}"
        self.max_depth = max_depth
        self.delay = delay
        self.same_domain_only = same_domain_only
        self.include_images = include_images
        self.use_browser = use_browser
        self.wait_time = wait_time
        
        self.visited_urls: Set[str] = set()
        self.crawled_data: Dict[str, Dict] = {}
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        
        # Initialize browser if requested
        self.browser = None
        self.browser_context = None
        if self.use_browser:
            try:
                from playwright.sync_api import sync_playwright
                self.playwright = sync_playwright()
                self.playwright_instance = self.playwright.__enter__()
                self.browser = self.playwright_instance.chromium.launch(headless=True)
                self.browser_context = self.browser.new_context(
                    viewport={'width': 1920, 'height': 1080},
                    user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                )
                print("Browser mode enabled - JavaScript rendering active")
            except ImportError:
                print("Warning: Playwright not installed. Install with: pip install playwright && playwright install chromium")
                print("Falling back to static HTML parsing...")
                self.use_browser = False
            except Exception as e:
                print(f"Warning: Could not initialize browser: {e}")
                print("Falling back to static HTML parsing...")
                self.use_browser = False
        
    def is_valid_url(self, url: str) -> bool:
        """Check if URL is valid and should be crawled"""
        if not url or url.startswith('#') or url.startswith('javascript:'):
            return False
        
        parsed = urlparse(url)
        # Skip non-HTTP(S) URLs
        if parsed.scheme not in ('http', 'https', ''):
            return False
        
        # Skip non-HTML files (images, CSS, JS, etc.)
        path_lower = parsed.path.lower()
        skip_extensions = ['.jpg', '.jpeg', '.png', '.gif', '.svg', '.ico', '.webp', '.bmp',
                          '.css', '.js', '.json', '.xml', '.pdf', '.zip', '.rar', '.tar', '.gz',
                          '.mp4', '.mp3', '.avi', '.mov', '.wmv', '.flv',
                          '.woff', '.woff2', '.ttf', '.eot', '.otf']
        if any(path_lower.endswith(ext) for ext in skip_extensions):
            return False
        
        # If same_domain_only is True, check if URL is in same domain
        if self.same_domain_only:
            if parsed.netloc and parsed.netloc != self.parsed_base_url.netloc:
                return False
        
        return True
    
    def normalize_url(self, url: str) -> str:
        """Normalize URL to avoid duplicates"""
        parsed = urlparse(url)
        # Remove fragment
        normalized = urlunparse((
            parsed.scheme or 'https',
            parsed.netloc or self.parsed_base_url.netloc,
            parsed.path or '/',
            parsed.params,
            parsed.query,
            ''  # Remove fragment
        ))
        return normalized.rstrip('/') or normalized
    
    def extract_text(self, soup: BeautifulSoup) -> str:
        """Extract all text content from the page"""
        text_parts = []
        
        # Extract all meta tags with content
        for meta in soup.find_all('meta'):
            content = meta.get('content')
            if content and content.strip():
                name = meta.get('name') or meta.get('property') or meta.get('itemprop') or ''
                # Include meaningful meta tags
                if any(keyword in name.lower() for keyword in ['description', 'title', 'keyword', 'og:', 'twitter:']):
                    text_parts.append(content.strip())
        
        # Extract JSON-LD structured data
        for script in soup.find_all('script', type='application/ld+json'):
            if script.string:
                try:
                    import json
                    data = json.loads(script.string)
                    # Recursively extract text from JSON-LD
                    def extract_from_json(obj, depth=0):
                        if depth > 5:  # Prevent infinite recursion
                            return
                        if isinstance(obj, dict):
                            for key, value in obj.items():
                                if isinstance(value, str) and value.strip() and len(value) > 5:
                                    if key.lower() in ['name', 'description', 'headline', 'text', 'content']:
                                        text_parts.append(value.strip())
                                elif isinstance(value, (dict, list)):
                                    extract_from_json(value, depth + 1)
                        elif isinstance(obj, list):
                            for item in obj:
                                extract_from_json(item, depth + 1)
                    extract_from_json(data)
                except:
                    pass
        
        # Extract from data attributes
        for tag in soup.find_all(attrs=lambda x: x and isinstance(x, dict) and any(k.startswith('data-') for k in x.keys())):
            if hasattr(tag, 'attrs') and isinstance(tag.attrs, dict):
                for attr, value in tag.attrs.items():
                    if attr.startswith('data-') and isinstance(value, str) and value.strip() and len(value) > 5:
                        # Skip data attributes that are likely URLs or IDs
                        if not value.startswith(('http', '/', '#', '{', '[')):
                            text_parts.append(value.strip())
        
        # Extract from common content containers
        for tag in soup.find_all(['div', 'section', 'article', 'main', 'header', 'footer', 'p', 'span', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6']):
            tag_text = tag.get_text(strip=True)
            if tag_text and len(tag_text) > 3:
                text_parts.append(tag_text)
        
        # Extract from alt and title attributes
        for tag in soup.find_all(['img', 'a', 'div', 'span']):
            for attr in ['alt', 'title', 'aria-label']:
                value = tag.get(attr)
                if value and value.strip() and len(value) > 3:
                    text_parts.append(value.strip())
        
        # Remove script and style elements for main text extraction
        soup_copy = BeautifulSoup(str(soup), 'html.parser')
        for script in soup_copy(["script", "style", "noscript"]):
            script.decompose()
        
        # Get main text
        main_text = soup_copy.get_text()
        # Clean up whitespace
        lines = (line.strip() for line in main_text.splitlines())
        chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
        main_text = ' '.join(chunk for chunk in chunks if chunk and len(chunk) > 1)
        if main_text:
            text_parts.append(main_text)
        
        # Remove duplicates and combine
        seen = set()
        unique_parts = []
        for part in text_parts:
            part_lower = part.lower()
            if part_lower not in seen and len(part) > 2:
                seen.add(part_lower)
                unique_parts.append(part)
        
        combined_text = ' '.join(unique_parts)
        return combined_text.strip()
    
    def extract_images(self, soup: BeautifulSoup, page_url: str) -> List[Dict]:
        """Extract all images from the page"""
        images = []
        img_tags = soup.find_all('img')
        
        for img in img_tags:
            img_data = {
                'src': None,
                'alt': img.get('alt', ''),
                'title': img.get('title', ''),
                'width': img.get('width', ''),
                'height': img.get('height', '')
            }
            
            # Get image source - check multiple attributes for lazy loading
            src = (img.get('src') or img.get('data-src') or img.get('data-lazy-src') 
                   or img.get('data-original') or img.get('data-url'))
            if src:
                # Convert relative URLs to absolute
                img_data['src'] = urljoin(page_url, src)
                images.append(img_data)
        
        return images
    
    def extract_links(self, soup: BeautifulSoup, page_url: str) -> List[str]:
        """Extract all links from the page - enhanced discovery"""
        links = []
        base_domain = self.parsed_base_url.netloc
        base_url_parsed = self.parsed_base_url
        
        # 1. Extract from <a> tags (most common)
        for link in soup.find_all('a', href=True):
            href = link['href']
            absolute_url = urljoin(page_url, href)
            if self.is_valid_url(absolute_url):
                normalized = self.normalize_url(absolute_url)
                if normalized not in self.visited_urls:
                    links.append(normalized)
        
        # 2. Extract from navigation menus (nav, menu, sidebar)
        for nav in soup.find_all(['nav', 'menu', 'ul', 'ol'], class_=re.compile(r'nav|menu|sidebar', re.I)):
            for link in nav.find_all('a', href=True):
                href = link['href']
                absolute_url = urljoin(page_url, href)
                if self.is_valid_url(absolute_url):
                    normalized = self.normalize_url(absolute_url)
                    if normalized not in self.visited_urls and normalized not in links:
                        links.append(normalized)
        
        # 3. Extract from buttons and clickable elements
        for element in soup.find_all(['button', 'div', 'span', 'li'], attrs={'onclick': True}):
            onclick = element.get('onclick', '')
            # Look for URLs in onclick handlers
            url_matches = re.findall(r'["\'](https?://[^"\']+)["\']', onclick)
            for match in url_matches:
                if self.is_valid_url(match):
                    normalized = self.normalize_url(match)
                    if normalized not in self.visited_urls and normalized not in links:
                        links.append(normalized)
        
        # 4. Check for links in data attributes (SPA routing)
        data_attrs = ['data-href', 'data-url', 'data-link', 'data-route', 'data-path', 
                     'data-navigate', 'data-to', 'data-target', 'data-page', 'href']
        for attr in data_attrs:
            for element in soup.find_all(attrs={attr: True}):
                href = element.get(attr)
                if href and isinstance(href, str) and not href.startswith('#') and not href.startswith('javascript:'):
                    absolute_url = urljoin(page_url, href)
                    if self.is_valid_url(absolute_url):
                        normalized = self.normalize_url(absolute_url)
                        if normalized not in self.visited_urls and normalized not in links:
                            links.append(normalized)
        
        # 5. Extract from meta tags (canonical, alternate)
        for meta in soup.find_all('meta'):
            for attr in ['content', 'href']:
                value = meta.get(attr)
                if value and isinstance(value, str) and value.startswith('http'):
                    if self.is_valid_url(value):
                        normalized = self.normalize_url(value)
                        if normalized not in self.visited_urls and normalized not in links:
                            links.append(normalized)
        
        # 6. Extract from link tags (alternate, canonical)
        for link_tag in soup.find_all('link', rel=True):
            href = link_tag.get('href')
            if href and isinstance(href, str):
                absolute_url = urljoin(page_url, href)
                if self.is_valid_url(absolute_url):
                    normalized = self.normalize_url(absolute_url)
                    if normalized not in self.visited_urls and normalized not in links:
                        links.append(normalized)
        
        # 7. Extract URLs from script tags (aggressive extraction for SPAs)
        for script in soup.find_all('script'):
            if script.string:
                script_content = script.string
                
                # Find absolute URLs
                url_pattern = rf'https?://{re.escape(base_domain)}[^\s"\'<>\)]+'
                found_urls = re.findall(url_pattern, script_content)
                for found_url in found_urls:
                    found_url = found_url.rstrip('.,;:!?)')
                    if self.is_valid_url(found_url):
                        normalized = self.normalize_url(found_url)
                        if normalized not in self.visited_urls and normalized not in links:
                            links.append(normalized)
                
                # Find relative URLs in various patterns
                relative_patterns = [
                    r'["\'](/[^"\']+)["\']',  # "/path" or '/path'
                    r'url\(["\']?([^"\')]+)["\']?\)',  # url("/path")
                    r'router\.(?:navigate|push|replace)\(["\']([^"\']+)["\']',  # router.navigate("/path")
                    r'history\.(?:push|replace)\(["\']([^"\']+)["\']',  # history.push("/path")
                    r'window\.location\s*=\s*["\']([^"\']+)["\']',  # window.location = "/path"
                    r'href\s*[:=]\s*["\']([^"\']+)["\']',  # href: "/path"
                    r'path\s*[:=]\s*["\']([^"\']+)["\']',  # path: "/path"
                    r'route\s*[:=]\s*["\']([^"\']+)["\']',  # route: "/path"
                    r'to\s*[:=]\s*["\']([^"\']+)["\']',  # to: "/path"
                ]
                for pattern in relative_patterns:
                    matches = re.findall(pattern, script_content)
                    for match in matches:
                        if isinstance(match, str) and match.startswith('/') and len(match) > 1:
                            # Skip API endpoints and static files
                            if not any(match.startswith(f'/{prefix}') for prefix in ['api/', 'static/', 'assets/', 'js/', 'css/', 'img/', 'images/']):
                                absolute_url = urljoin(page_url, match)
                                if self.is_valid_url(absolute_url):
                                    normalized = self.normalize_url(absolute_url)
                                    if normalized not in self.visited_urls and normalized not in links:
                                        links.append(normalized)
                
                # Look for route definitions (common in React Router, Vue Router, etc.)
                route_patterns = [
                    r'path:\s*["\']([^"\']+)["\']',
                    r'component:\s*["\']([^"\']+)["\']',
                    r'["\']([^"\']+)["\']\s*:\s*\{',  # Route object keys
                ]
                for pattern in route_patterns:
                    matches = re.findall(pattern, script_content)
                    for match in matches:
                        if isinstance(match, str) and match.startswith('/') and len(match) > 1:
                            absolute_url = urljoin(page_url, match)
                            if self.is_valid_url(absolute_url):
                                normalized = self.normalize_url(absolute_url)
                                if normalized not in self.visited_urls and normalized not in links:
                                    links.append(normalized)
        
        # 8. Extract from JSON-LD structured data
        for script in soup.find_all('script', type='application/ld+json'):
            if script.string:
                try:
                    import json
                    data = json.loads(script.string)
                    def extract_urls_from_json(obj, depth=0):
                        if depth > 5:
                            return
                        if isinstance(obj, dict):
                            for key, value in obj.items():
                                if key.lower() in ['url', 'href', 'link', 'sameas', 'mainentityofpage']:
                                    if isinstance(value, str) and self.is_valid_url(value):
                                        normalized = self.normalize_url(value)
                                        if normalized not in self.visited_urls and normalized not in links:
                                            links.append(normalized)
                                elif isinstance(value, (dict, list)):
                                    extract_urls_from_json(value, depth + 1)
                        elif isinstance(obj, list):
                            for item in obj:
                                extract_urls_from_json(item, depth + 1)
                    extract_urls_from_json(data)
                except:
                    pass
        
        # 9. Extract from iframes
        for iframe in soup.find_all('iframe', src=True):
            src = iframe.get('src')
            if src and isinstance(src, str) and src.startswith('http'):
                if self.is_valid_url(src):
                    normalized = self.normalize_url(src)
                    if normalized not in self.visited_urls and normalized not in links:
                        links.append(normalized)
        
        # 10. Extract from form actions
        for form in soup.find_all('form', action=True):
            action = form.get('action')
            if action and isinstance(action, str):
                absolute_url = urljoin(page_url, action)
                if self.is_valid_url(absolute_url):
                    normalized = self.normalize_url(absolute_url)
                    if normalized not in self.visited_urls and normalized not in links:
                        links.append(normalized)
        
        return links
    
    def discover_sitemap_urls(self) -> List[str]:
        """Try to discover URLs from sitemap.xml"""
        sitemap_urls = []
        sitemap_paths = ['/sitemap.xml', '/sitemap_index.xml', '/Sitemap_index.xml', '/robots.txt']
        sitemaps_to_parse = []
        
        # First, find sitemap files
        for path in sitemap_paths:
            try:
                sitemap_url = urljoin(self.base_url, path)
                response = self.session.get(sitemap_url, timeout=5)
                if response.status_code == 200:
                    if 'robots.txt' in path:
                        # Extract sitemap URLs from robots.txt
                        for line in response.text.split('\n'):
                            if line.lower().startswith('sitemap:'):
                                sitemap_url = line.split(':', 1)[1].strip()
                                if self.is_valid_url(sitemap_url):
                                    sitemaps_to_parse.append(sitemap_url)
                    elif 'sitemap' in path.lower():
                        sitemaps_to_parse.append(sitemap_url)
            except:
                continue
        
        # Parse all discovered sitemaps
        for sitemap_url in sitemaps_to_parse:
            try:
                response = self.session.get(sitemap_url, timeout=10)
                if response.status_code == 200:
                    soup = BeautifulSoup(response.content, 'xml')
                    
                    # Check if it's a sitemap index (contains sitemap tags)
                    sitemap_tags = soup.find_all('sitemap')
                    if sitemap_tags:
                        # It's a sitemap index, extract individual sitemap URLs
                        for sitemap_tag in sitemap_tags:
                            loc = sitemap_tag.find('loc')
                            if loc and loc.string:
                                sub_sitemap_url = loc.string.strip()
                                # Recursively parse sub-sitemaps
                                try:
                                    sub_response = self.session.get(sub_sitemap_url, timeout=10)
                                    if sub_response.status_code == 200:
                                        sub_soup = BeautifulSoup(sub_response.content, 'xml')
                                        url_tags = sub_soup.find_all('url')
                                        for url_tag in url_tags:
                                            url_loc = url_tag.find('loc')
                                            if url_loc and url_loc.string:
                                                url = url_loc.string.strip()
                                                if self.is_valid_url(url):
                                                    sitemap_urls.append(self.normalize_url(url))
                                except:
                                    continue
                    else:
                        # Regular sitemap with URLs
                        url_tags = soup.find_all('url')
                        for url_tag in url_tags:
                            loc = url_tag.find('loc')
                            if loc and loc.string:
                                url = loc.string.strip()
                                if self.is_valid_url(url):
                                    sitemap_urls.append(self.normalize_url(url))
            except:
                continue
        
        return sitemap_urls
    
    def fetch_page_content(self, url: str) -> Optional[str]:
        """Fetch page content using either browser or requests"""
        if self.use_browser and self.browser_context:
            try:
                page = self.browser_context.new_page()
                # Try networkidle first, but fallback to load if it times out
                try:
                    page.goto(url, wait_until='networkidle', timeout=30000)
                except:
                    # Fallback to 'load' event if networkidle times out
                    try:
                        page.goto(url, wait_until='load', timeout=30000)
                    except:
                        # Last resort: just navigate and wait
                        page.goto(url, timeout=30000)
                
                # Wait for content to load
                page.wait_for_timeout(self.wait_time * 1000)
                
                # Try to interact with page to reveal more content
                try:
                    # Click common buttons that might reveal content (cookie accept, etc.)
                    accept_selectors = [
                        'button:has-text("Accept")',
                        'button:has-text("I understand")',
                        '[data-testid*="accept"]',
                        '[id*="accept"]',
                        '.cookie-accept',
                        '#cookie-accept'
                    ]
                    for selector in accept_selectors:
                        try:
                            button = page.query_selector(selector)
                            if button:
                                button.click()
                                page.wait_for_timeout(1000)  # Wait for content to load
                                break
                        except:
                            continue
                except:
                    pass
                
                # Scroll to trigger lazy loading
                try:
                    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    page.wait_for_timeout(1000)
                    page.evaluate("window.scrollTo(0, 0)")
                    page.wait_for_timeout(500)
                except:
                    pass
                
                content = page.content()
                page.close()
                return content
            except Exception as e:
                print(f"  Browser error (falling back to static): {str(e)[:100]}")
                # Fallback to requests
                pass
        
        # Use requests for static HTML
        try:
            response = self.session.get(url, timeout=10, allow_redirects=True)
            response.raise_for_status()
            content_type = response.headers.get('Content-Type', '').lower()
            if 'text/html' not in content_type:
                return None
            return response.text
        except Exception as e:
            print(f"  Request error: {str(e)}")
            return None
    
    def crawl_page(self, url: str) -> Optional[Dict]:
        """Crawl a single page and extract data"""
        try:
            print(f"Crawling: {url}")
            
            # Fetch page content
            html_content = self.fetch_page_content(url)
            if not html_content:
                return None
            
            # Parse HTML
            try:
                soup = BeautifulSoup(html_content, 'html.parser')
            except:
                soup = BeautifulSoup(html_content, 'html.parser')
            
            # Extract title from multiple sources
            title = ''
            if soup.title and soup.title.string:
                title = soup.title.string.strip()
            if not title:
                # Try meta og:title
                og_title = soup.find('meta', attrs={'property': 'og:title'})
                if og_title and og_title.get('content'):
                    title = og_title.get('content').strip()
            if not title:
                # Try meta name="title"
                meta_title = soup.find('meta', attrs={'name': 'title'})
                if meta_title and meta_title.get('content'):
                    title = meta_title.get('content').strip()
            if not title:
                # Try og:site_name
                og_site = soup.find('meta', attrs={'property': 'og:site_name'})
                if og_site and og_site.get('content'):
                    title = og_site.get('content').strip()
            if not title:
                # Try h1
                h1 = soup.find('h1')
                if h1 and h1.get_text():
                    title = h1.get_text().strip()
            if not title:
                # Try to extract from URL as fallback
                parsed_url = urlparse(url)
                if parsed_url.path and parsed_url.path != '/':
                    # Use the last part of the path
                    path_parts = [p for p in parsed_url.path.split('/') if p]
                    if path_parts:
                        title = path_parts[-1].replace('-', ' ').replace('_', ' ').title()
            
            # Extract data
            page_data = {
                'url': url,
                'title': title,
                'text': self.extract_text(soup),
                'links': []
            }
            
            if self.include_images:
                page_data['images'] = self.extract_images(soup, url)
            
            # Extract links for further crawling
            page_data['links'] = self.extract_links(soup, url)
            
            return page_data
            
        except requests.RequestException as e:
            print(f"Error crawling {url}: {str(e)}")
            return None
        except Exception as e:
            print(f"Unexpected error crawling {url}: {str(e)}")
            return None
    
    def discover_common_urls(self) -> List[str]:
        """Try to discover URLs using common patterns"""
        common_urls = []
        base_path = self.parsed_base_url.path.rstrip('/')
        
        # Common URL patterns to try (expanded list)
        common_paths = [
            '/', '/home', '/index', '/about', '/contact', '/services',
            '/products', '/blog', '/news', '/help', '/faq', '/support',
            '/pages', '/page', '/sitemap', '/search', '/login', '/register',
            '/terms', '/privacy', '/legal', '/careers', '/jobs', '/team',
            '/company', '/history', '/mission', '/values', '/locations',
            '/destinations', '/routes', '/flights', '/booking', '/book',
            '/check-in', '/manage', '/my-account', '/profile', '/settings'
        ]
        
        # Language/region variations (common in international sites)
        langs = ['en', 'eng', 'he', 'ar', 'fr', 'es', 'de', 'it']
        regions = ['israel', 'usa', 'europe', 'asia', 'america']
        
        for path in common_paths:
            url = urljoin(self.base_url, path)
            normalized = self.normalize_url(url)
            if normalized not in self.visited_urls:
                common_urls.append(normalized)
            
            # Try with language prefixes (limit to avoid too many)
            for lang in langs[:3]:
                lang_path = f'/{lang}{path}' if path != '/' else f'/{lang}'
                url = urljoin(self.base_url, lang_path)
                normalized = self.normalize_url(url)
                if normalized not in self.visited_urls and normalized not in common_urls:
                    common_urls.append(normalized)
        
        return common_urls
    
    def crawl(self) -> Dict:
        """Main crawling method - recursively crawls all levels"""
        # Queue: (url, depth)
        queue = deque([(self.base_url, 0)])
        
        # Try to discover URLs from sitemap
        print("Discovering URLs from sitemap...")
        sitemap_urls = self.discover_sitemap_urls()
        for url in sitemap_urls[:200]:  # Limit to first 200 to avoid too many
            normalized = self.normalize_url(url)
            if normalized not in self.visited_urls:
                queue.append((normalized, 1))
        if sitemap_urls:
            print(f"Found {len(sitemap_urls)} URLs from sitemap, added {min(200, len(sitemap_urls))} to queue")
        
        # Also try common URL patterns
        print("Trying common URL patterns...")
        common_urls = self.discover_common_urls()
        for url in common_urls:
            normalized = self.normalize_url(url)
            if normalized not in self.visited_urls:
                queue.append((normalized, 1))
        if common_urls:
            print(f"Added {len(common_urls)} common URL patterns to queue")
        
        print(f"\nStarting crawl with {len(queue)} URLs in queue...")
        print("-" * 50)
        
        pages_crawled = 0
        while queue:
            url, depth = queue.popleft()
            
            # Check depth limit
            if self.max_depth is not None and depth > self.max_depth:
                continue
            
            # Skip if already visited
            normalized_url = self.normalize_url(url)
            if normalized_url in self.visited_urls:
                continue
            
            self.visited_urls.add(normalized_url)
            
            # Crawl the page
            page_data = self.crawl_page(normalized_url)
            
            if page_data:
                self.crawled_data[normalized_url] = page_data
                pages_crawled += 1
                
                # Add discovered links to queue for recursive crawling
                discovered_links = page_data.get('links', [])
                if discovered_links:
                    print(f"  -> Found {len(discovered_links)} links on this page")
                    for link in discovered_links:
                        link_normalized = self.normalize_url(link)
                        if link_normalized not in self.visited_urls:
                            queue.append((link_normalized, depth + 1))
            
            # Respect rate limiting
            time.sleep(self.delay)
            
            # Progress update every 10 pages
            if pages_crawled % 10 == 0:
                print(f"Progress: {pages_crawled} pages crawled, {len(queue)} URLs in queue")
        
        print(f"\nCrawl complete: {pages_crawled} pages crawled")
        return self.crawled_data
    
    def to_json(self, output_file: Optional[str] = None, indent: int = 2) -> str:
        """Convert crawled data to JSON format"""
        output = {
            'base_url': self.base_url,
            'total_pages': len(self.crawled_data),
            'pages': list(self.crawled_data.values())
        }
        
        json_str = json.dumps(output, indent=indent, ensure_ascii=False)
        
        if output_file:
            # Create output directory if it doesn't exist
            os.makedirs(os.path.dirname(output_file) if os.path.dirname(output_file) else '.', exist_ok=True)
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write(json_str)
            print(f"\nJSON output saved to: {output_file}")
        
        return json_str
    
    def close(self):
        """Clean up browser resources"""
        if self.browser_context:
            self.browser_context.close()
        if self.browser:
            self.browser.close()
        if hasattr(self, 'playwright_instance') and self.playwright_instance:
            try:
                self.playwright.__exit__(None, None, None)
            except:
                pass


def main():
    parser = argparse.ArgumentParser(
        description='Convert any website into JSON format (recursive crawling)'
    )
    parser.add_argument('url', help='Starting URL to crawl')
    parser.add_argument('-o', '--output', default='output/output.json',
                       help='Output JSON file (default: output/output.json)')
    parser.add_argument('-d', '--depth', type=int, default=None,
                       help='Maximum depth to crawl (default: unlimited)')
    parser.add_argument('--delay', type=float, default=0.5,
                       help='Delay between requests in seconds (default: 0.5)')
    parser.add_argument('--cross-domain', action='store_true',
                       help='Allow crawling cross-domain links (default: same domain only)')
    parser.add_argument('--no-images', action='store_true',
                       help='Skip image extraction')
    parser.add_argument('--use-browser', action='store_true',
                       help='Use headless browser to render JavaScript (slower but extracts JS-rendered content)')
    parser.add_argument('--wait-time', type=int, default=3,
                       help='Time to wait for page load when using browser (seconds, default: 3)')
    
    args = parser.parse_args()
    
    # Validate URL
    if not args.url.startswith(('http://', 'https://')):
        args.url = 'https://' + args.url
    
    print(f"Starting crawl of: {args.url}")
    print(f"Max depth: {args.depth if args.depth else 'Unlimited'}")
    print(f"Same domain only: {not args.cross_domain}")
    print(f"Include images: {not args.no_images}")
    print(f"Browser mode: {'Enabled (JavaScript rendering)' if args.use_browser else 'Disabled (static HTML only)'}")
    print("-" * 50)
    
    crawler = Web2JSONCrawler(
        base_url=args.url,
        max_depth=args.depth,
        delay=args.delay,
        same_domain_only=not args.cross_domain,
        include_images=not args.no_images,
        use_browser=args.use_browser,
        wait_time=args.wait_time
    )
    
    try:
        crawler.crawl()
        crawler.to_json(output_file=args.output)
        print(f"\nCrawling complete! Found {len(crawler.crawled_data)} pages.")
    except KeyboardInterrupt:
        print("\n\nCrawling interrupted by user. Saving partial results...")
        crawler.to_json(output_file=args.output)
        crawler.close()
        sys.exit(1)
    except Exception as e:
        print(f"\nError: {str(e)}")
        crawler.close()
        sys.exit(1)
    finally:
        crawler.close()


if __name__ == '__main__':
    main()

