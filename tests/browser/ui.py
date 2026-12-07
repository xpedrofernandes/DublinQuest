"""Navigate the real workspace controls before testing contextual content.

These helpers do not change DOM visibility, API responses or application state
outside the same buttons available to a visitor.
"""

import re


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
    if not page.locator('#follow-view').is_visible():
        if page.locator('#mobile-follow').is_visible(): page.locator('#mobile-follow').click()
        else: page.locator('[data-activity="explore"]').click()
    page.locator('#follow-view').click()


def edit(page):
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
    current = lambda: int(page.locator('#planning-steps [aria-current="step"]').inner_text().split(' · ')[0])
    while current() > step:
        page.locator('#planning-back').click()
    while current() < step:
        before = current()
        page.locator('#planning-next').click()
        assert current() == before + 1, 'Planning validation prevented the requested step'
