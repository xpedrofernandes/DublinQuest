"""Navigate the real workspace controls before testing contextual content.

These helpers do not change DOM visibility, API responses or application state
outside the same buttons available to a visitor.
"""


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
