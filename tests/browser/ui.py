"""Shared browser helpers for fixture safety, contrast and workspace navigation.

These helpers do not change DOM visibility, API responses or application state
outside the same buttons available to a visitor.
"""
import base64
import os
import re
from urllib.parse import urlsplit

CHROME = os.environ.get('DQ_CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
TILE = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1kAAAAASUVORK5CYII=')


def disposable_base():
    """Require deliberate opt-in to a loopback fixture server, never a public site."""
    url = os.environ.get('DQ_TEST_URL', '').rstrip('/')
    target = urlsplit(url)
    if (os.environ.get('DQ_DISPOSABLE_TEST_DB') != '1' or target.scheme != 'http'
            or target.hostname not in ('localhost', '127.0.0.1')
            or target.port in (None, 80, 8000) or target.username or target.password
            or target.path or target.query or target.fragment):
        raise ValueError('Use the disposable time_server.py fixture with DQ_TEST_URL=http://localhost:8001 and DQ_DISPOSABLE_TEST_DB=1. Normal local and production targets are refused.')
    return url


def idle(page):
    page.wait_for_function("!document.querySelector('main').hasAttribute('aria-busy')")


def text_contrast(colors):
    """Calculate contrast from the opaque foreground/background computed by Chrome."""
    def luminance(rgb):
        channels = [int(c) / 255 for c in re.findall(r'\d+', rgb)[:3]]
        linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in channels]
        return sum(c * w for c, w in zip(linear, [.2126, .7152, .0722]))
    dark, light = sorted(map(luminance, colors))
    return (light + .05) / (dark + .05)


def itinerary(page):
    if page.locator('#itinerary-view').is_visible():
        if page.locator('#itinerary-view').get_attribute('aria-pressed') != 'true':
            page.locator('#itinerary-view').click()
    else:
        if page.locator('#journey-link').is_visible(): page.locator('#journey-link').click()
        else:
            page.locator('[data-activity="explore"]').click()
            page.locator('#itinerary-view').click()


def follow(page):
    if page.locator('#mobile-follow').is_visible():
        page.locator('#mobile-follow').click()
    else:
        if not page.locator('#follow-view').is_visible():
            page.locator('[data-activity="explore"]').click()
        page.locator('#follow-view').click()


def edit(page):
    if page.locator('#edit-quest').is_visible():
        page.locator('#edit-quest').click()
        return
    choices = page.locator('[data-edit-quest]:visible')
    if choices.count(): choices.first.click()
    else: page.locator('#map-edit').click()


def route_info(page):
    if page.locator('#map').is_hidden():
        page.locator('#mobile-map').click()
    if not page.locator('#route-details').evaluate('(element) => element.open'):
        page.locator('#route-details > summary').click()


def walking_ready(page):
    # The route legend is deliberately secondary. Check successful routing state
    # without opening a different screen; suites also assert actual map geometry.
    page.wait_for_function("!document.querySelector('#walking-summary').hidden")


def planning(page, step):
    """Use visible Back/Continue controls, retaining real form validation."""
    if page.locator('#builder').is_hidden() and page.locator('#mobile-plan').is_visible():
        page.locator('#mobile-plan').click()
    def current():
        return page.locator('#planning-steps li').evaluate_all(
            "items => items.findIndex(item => item.getAttribute('aria-current') === 'step') + 1")
    while current() > step:
        page.locator('#planning-back').click()
    while current() < step:
        before = current()
        page.locator('#planning-next').click()
        assert current() == before + 1, 'Planning validation prevented the requested step'
