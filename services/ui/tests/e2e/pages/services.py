"""Page object model for the service-health page (services.html)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.sync_api import Locator, Page


class ServicesPage:
    """Encapsulates interactions with the service-health page and nav indicator."""

    URL_PATH = "/services.html"
    HEALTH_API_GLOB = "**/api/services/health"

    def __init__(self, page: Page, base_url: str) -> None:
        self._page = page
        self._base_url = base_url

    # --- Navigation ---

    def navigate(self) -> None:
        """Navigate to the service-health page and wait for the document."""
        self.navigate_to(self.URL_PATH)

    def navigate_to(self, path: str) -> None:
        """Navigate to any UI page; every page carries the nav indicator."""
        self._page.goto(f"{self._base_url}{path}")
        self._page.wait_for_load_state("domcontentloaded")

    # --- Service list ---

    @property
    def service_list(self) -> Locator:
        """The polite live region holding the seven service rows."""
        return self._page.locator("#service-list")

    @property
    def rows(self) -> Locator:
        """All service rows, in document order."""
        return self._page.locator("#service-list [data-service-id]")

    def row(self, service_id: str) -> Locator:
        """The row of one service."""
        return self._page.locator(f'#service-list [data-service-id="{service_id}"]')

    def name(self, service_id: str) -> Locator:
        """The visible name of one service."""
        return self.row(service_id).locator(".service-name")

    def state(self, service_id: str) -> Locator:
        """The state of one service, as words."""
        return self.row(service_id).locator(".service-state")

    def row_ids(self) -> list[str]:
        """Service ids in the order the rows are shown."""
        return [
            str(value)
            for value in self.rows.evaluate_all(
                "rows => rows.map(row => row.getAttribute('data-service-id'))"
            )
        ]

    # --- Page controls ---

    @property
    def refresh_button(self) -> Locator:
        """The "Check now" button."""
        return self._page.locator("#service-refresh")

    @property
    def poll_info(self) -> Locator:
        """The refresh interval and last poll time."""
        return self._page.locator("#service-poll-info")

    @property
    def list_error(self) -> Locator:
        """The alert shown when the health endpoint itself cannot be reached."""
        return self._page.locator("#service-list-error")

    # --- Navigation bar (present on every page) ---

    @property
    def indicator(self) -> Locator:
        """The nav status indicator linking to the service-health page."""
        return self._page.locator("nav #service-status")

    @property
    def nav_link(self) -> Locator:
        """The primary nav link named exactly "Services"."""
        return self._page.locator("nav").get_by_role("link", name="Services", exact=True)
