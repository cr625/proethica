"""Verify JavaScript-dependent features execute correctly in the browser."""

import pytest


pytestmark = pytest.mark.e2e

CASE_ID = 7  # Primary demo case


class TestStep4PhaseCards:
    """Phase cards on step4 entities page expand/collapse on click."""

    def test_phase_card_toggle(self, page, base_url):
        page.goto(
            f"{base_url}/scenario_pipeline/case/{CASE_ID}/step4/entities"
        )
        # Find a phase card header that toggles a collapse
        headers = page.locator(".phase-card .card-header")
        if headers.count() == 0:
            pytest.skip("No phase cards present on this case")

        header = headers.first
        # The collapse body associated with this card
        card = header.locator("..")
        collapse = card.locator(".collapse, .collapsing")
        if collapse.count() == 0:
            pytest.skip("Phase card has no collapsible body")

        # Click to toggle
        header.click()
        page.wait_for_timeout(500)
        # After click, the collapse should have toggled its 'show' class
        # (either added or removed depending on initial state)


class TestStep4FullViewTabs:
    """Tab navigation on the step4 full view page."""

    def test_counts_match_review_content(self, page, base_url):
        page.goto(f"{base_url}/scenario_pipeline/case/{CASE_ID}/step4/review")
        page.locator("#entities-tab-badge:not(:empty)").wait_for()
        assert page.locator("#reviewTabs .badge").count() == 8
        combined = page.locator("#narrative .case-reading").count() > 0
        for tab, rows in {
            "provisions": "#provisions .provision-card",
            "precedents": "#precedents .precedent-item",
            "questions": "#questions .qc-board-question",
            "decision-points": "#decisionpoints .case-argument" if combined else "#decisionpoints .dp-card",
            "timeline": "#timeline .tl-compact-node",
            "narrative": ("#narrative .case-moment" if combined else
                          "#narrative .synthview .mb-4 > [id] strong .char-mention"),
        }.items():
            badge = page.locator(f"#{tab}-tab .badge")
            assert badge.text_content() == str(page.locator(rows).count()), tab

        page.locator("#fullgraph-tab").click()
        entities = page.locator("#entities-tab-badge")
        assert page.locator("#d3-node-count").text_content().startswith(
            f"Showing {entities.text_content()} of "
        )
        categories = page.locator("#fullgraph .card-header .badge")
        assert sum(int(text.split()[-1]) for text in categories.all_text_contents() if text) == int(
            entities.text_content()
        )
        page.locator("#d3-search").fill("no-such-entity-in-this-case")
        assert entities.text_content() == "0"
        assert all(text.endswith(" 0") for text in categories.all_text_contents() if text)

        page.locator("#graph-tab").click()
        flow = page.locator("#flow-tab-badge")
        initial = page.evaluate("""() => {
            const {provisions, questions, conclusions} = window.STEP4_FLOW_DATA;
            return provisions.length + questions.length + conclusions.length;
        }""")
        assert flow.text_content() == str(initial)
        page.locator('label[for="show-entities"]').click()
        assert page.locator("#flow-node-count").text_content().startswith(f"{flow.text_content()} node")

    def test_decision_links_use_review_tabs(self, page, base_url):
        page.goto(f"{base_url}/scenario_pipeline/case/{CASE_ID}/step4/review#narrative")
        if not page.locator("#narrative .case-reading").count():
            pytest.skip("The combined reader is disabled on this server")

        link = page.locator("#moment-1 a").first
        key = link.get_attribute("href").split("/")[1]
        link.click()
        argument = page.locator(f"#argument-{key}")
        argument.locator("details[open] dd").first.wait_for()
        assert page.locator("#decision-points-tab.active").is_visible()
        argument.locator('a[href="#narrative/1"]').click()
        page.locator("#narrative.active #moment-1:focus").wait_for()
        assert page.locator("#narrative-tab.active").is_visible()

        page.locator("#questions-tab").click()
        page.locator("#questions.active").wait_for()
        assert page.url.endswith("#questions")
        page.locator("#decision-points-tab").click()
        page.locator("#decisionpoints.active").wait_for()
        assert page.url.endswith("#reasoning")
        assert argument.locator("details[open]").is_visible()

    def test_tab_switching(self, page, base_url):
        page.goto(
            f"{base_url}/scenario_pipeline/case/{CASE_ID}/step4/review"
        )
        # Click the Provisions tab
        provisions_tab = page.locator("#provisions-tab")
        if provisions_tab.count() == 0:
            pytest.skip("Provisions tab not present")

        provisions_tab.click()
        page.wait_for_timeout(300)

        # The provisions pane should now be visible
        provisions_pane = page.locator("#provisions")
        assert provisions_pane.is_visible()

        # Switch to another tab
        entities_tab = page.locator("#fullgraph-tab")
        entities_tab.click()
        page.wait_for_timeout(300)
        fullgraph_pane = page.locator("#fullgraph")
        assert fullgraph_pane.is_visible()

    def test_hash_navigation(self, page, base_url):
        """Loading the page with a hash activates the corresponding tab."""
        page.goto(
            f"{base_url}/scenario_pipeline/case/{CASE_ID}/step4/review#provisions"
        )
        page.wait_for_timeout(500)
        provisions_pane = page.locator("#provisions")
        assert provisions_pane.is_visible()


class TestEntityReviewAccordion:
    """Entity detail accordions expand on click."""

    def test_details_expand(self, page, base_url):
        page.goto(
            f"{base_url}/scenario_pipeline/case/{CASE_ID}/step4/entities"
        )
        toggles = page.locator(".details-toggle")
        if toggles.count() == 0:
            pytest.skip("No entity detail toggles present")

        # Click the first toggle
        toggles.first.click()
        page.wait_for_timeout(500)
        # The associated collapse panel should become visible
        # (Bootstrap adds 'show' class to .collapse elements)
        visible_details = page.locator(".entity-card .collapse.show")
        assert visible_details.count() >= 1


class TestCasesListFilters:
    """Filter controls on the cases list page."""

    def test_world_filter_present(self, page, base_url):
        page.goto(f"{base_url}/cases/")
        world_filter = page.locator("#worldFilter")
        assert world_filter.is_visible()
        # Should have at least the "All Worlds" option
        options = world_filter.locator("option")
        assert options.count() >= 1


class TestCsrfTokenPresent:
    """Verify the CSRF meta tag is rendered (required for JS fetch calls)."""

    def test_csrf_meta_tag(self, page, base_url):
        page.goto(f"{base_url}/")
        meta = page.locator("meta[name='csrf-token']")
        assert meta.count() == 1
        assert meta.get_attribute("content") != ""
