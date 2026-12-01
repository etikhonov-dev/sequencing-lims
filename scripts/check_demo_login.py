"""Follow the reviewer's demo sign-in form against a running Compose stack."""
import sys
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, build_opener


class DemoForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_demo = False
        self.fields = {}
        self.button_text = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.in_demo = attrs.get('id') == 'demo-login' and attrs.get('method') == 'post'
        elif tag == 'input' and self.in_demo and 'name' in attrs:
            self.fields[attrs['name']] = attrs.get('value', '')

    def handle_data(self, data):
        if self.in_demo:
            self.button_text.append(data.strip())

    def handle_endtag(self, tag):
        if tag == 'form':
            self.in_demo = False


def main(base):
    browser = build_opener(HTTPCookieProcessor(CookieJar()))
    with browser.open(base, timeout=10) as login:
        assert urlsplit(login.url).path == '/login/', 'Expected a staff sign-in page'
        form = DemoForm()
        form.feed(login.read().decode())
        assert 'Enter local demo' in form.button_text, 'Missing reviewer sign-in button'
        login_url = login.url
    with browser.open(login_url, urlencode(form.fields).encode(), timeout=10) as register:
        assert urlsplit(register.url).path == '/', 'Demo sign-in did not open the register'
        assert 'href="/runs/R-020/"' in register.read().decode(), 'Seeded run missing from register'
    with browser.open(urljoin(base, '/runs/R-020/'), timeout=10) as run:
        assert 'DS:R-020:S-0101' in run.read().decode(), 'Expected dataset missing from run'
    print('Demo sign-in opened the register and seeded run R-020.')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8000/')
