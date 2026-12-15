"""Recipient staging (fail closed) and the rendered note."""

from __future__ import annotations

import pytest

from marketbrief.deliver.email_html import render_email
from marketbrief.deliver.recipients import RecipientError, resolve_recipients
from marketbrief.generate.generator import BriefNarrative
from marketbrief.news.search import CalendarItem, NewsBundle

from test_verify import _snapshot, NEWS


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in ("OWNER_EMAIL", "RECIPIENTS_TEST", "RECIPIENTS_FULL",
                "EMAIL_FROM", "EMAIL_REPLY_TO"):
        monkeypatch.delenv(var, raising=False)


class TestRecipients:
    def test_self_tier_owner_only(self, monkeypatch):
        monkeypatch.setenv("OWNER_EMAIL", "me@example.com")
        monkeypatch.setenv("EMAIL_FROM", "Note <note@resend.dev>")
        r = resolve_recipients("self")
        assert r.to == ["me@example.com"] and r.bcc == []

    def test_full_tier_uses_bcc_not_to(self, monkeypatch):
        monkeypatch.setenv("OWNER_EMAIL", "me@example.com")
        monkeypatch.setenv("EMAIL_FROM", "Note <note@example.ca>")
        monkeypatch.setenv("RECIPIENTS_FULL", "md1@bank.com, md2@bank.com")
        r = resolve_recipients("full")
        assert r.to == ["me@example.com"]
        assert r.bcc == ["md1@bank.com", "md2@bank.com"]

    def test_shared_test_domain_blocks_beyond_self(self, monkeypatch):
        monkeypatch.setenv("OWNER_EMAIL", "me@example.com")
        monkeypatch.setenv("EMAIL_FROM", "Note <onboarding@resend.dev>")
        monkeypatch.setenv("RECIPIENTS_TEST", "friend@example.com")
        with pytest.raises(RecipientError, match="shared test domain"):
            resolve_recipients("test")

    def test_empty_list_fails_closed(self, monkeypatch):
        monkeypatch.setenv("OWNER_EMAIL", "me@example.com")
        monkeypatch.setenv("EMAIL_FROM", "Note <n@example.ca>")
        with pytest.raises(RecipientError, match="RECIPIENTS_FULL"):
            resolve_recipients("full")

    def test_bad_address_rejected(self, monkeypatch):
        monkeypatch.setenv("OWNER_EMAIL", "not-an-email")
        monkeypatch.setenv("EMAIL_FROM", "Note <n@example.ca>")
        with pytest.raises(RecipientError, match="invalid email"):
            resolve_recipients("self")

    def test_unknown_tier_rejected(self):
        with pytest.raises(RecipientError, match="unknown"):
            resolve_recipients("everyone")


def _narrative() -> BriefNarrative:
    return BriefNarrative(
        three_points=[
            "GoC 10Y fell 21bp on the week to 3.78%.",
            "HY OAS widened 24bp to 340bp.",
            "Canada-US 10Y at -118bp, 9bp wider.",
        ],
        canada_comment="Front end led the rally.",
        us_comment="Treasuries outran GoC by 9bp at the 10Y point.",
        africa_comment="Naira drifted 0.84% weaker on the week to 1373.",
        model="test-model",
    )


class TestRender:
    def test_weekly_framing_and_sections(self, cfg):
        subject, html, text = render_email(cfg, _snapshot(), _narrative(), NEWS,
                                           tier="self")
        assert "Friday Markets Note" in subject and "week ending" in subject
        assert "Blackleaf" not in html and "Blackleaf" not in text
        assert "The week in three" in html
        assert "Canada: rates" in html
        assert "1 week" in html  # weekly column is present and labelled
        assert "3.78%" in html

    def test_canada_precedes_united_states(self, cfg):
        _, html, _ = render_email(cfg, _snapshot(), _narrative(), NEWS, tier="self")
        assert html.index("Canada: rates") < html.index("United States")

    def test_africa_section_states_the_credit_proxy_caveat(self, cfg):
        # The section must never read as a Nigerian spread tracker.
        _, html, _ = render_email(cfg, _snapshot(), _narrative(), NEWS, tier="self")
        assert "Africa: macro, oil and sovereign credit" in html
        assert "not a Nigerian spread" in html
        assert "composite, not the CBN official window" in html

    def test_africa_news_items_render_with_sources(self, cfg):
        from marketbrief.news.search import NewsItem
        news = NewsBundle(items=[], africa_items=[NewsItem(
            headline="CBN holds the policy rate",
            detail="Held at the December meeting.",
            source_name="Reuters", url="https://reuters.com/africa/x1")])
        _, html, text = render_email(cfg, _snapshot(), _narrative(), news, tier="self")
        assert "CBN holds the policy rate" in html
        assert "https://reuters.com/africa/x1" in html and "[Reuters]" in text

    def test_africa_sits_after_us_and_before_news(self, cfg):
        news = NewsBundle(items=NEWS.items)
        _, html, _ = render_email(cfg, _snapshot(), _narrative(), news, tier="self")
        assert html.index("United States") < html.index("Africa:") < html.index(">News<")

    def test_section_order_matches_house_style(self, cfg):
        news = NewsBundle(items=NEWS.items, calendar=NEWS.calendar)
        n = _narrative()
        # Give every section something to say so all of them render.
        n.fx_commodities_comment = "USD/CAD held its range."
        n.equities_comment = "TSX outperformed."
        n.watch_comment = "Canada CPI lands Tuesday."
        _, html, _ = render_email(cfg, _snapshot(), n, news, tier="self")
        order = ["Canada: rates", "United States", "Africa:", "News",
                 "FX and commodities", "Equities", "What to watch"]
        found = [html.index(s) for s in order]
        assert found == sorted(found)

    def test_no_em_dashes_in_chrome(self, cfg):
        _, html, text = render_email(cfg, _snapshot(), _narrative(), NEWS, tier="self")
        assert "—" not in html and "—" not in text

    def test_outlook_safe_layout(self, cfg):
        _, html, _ = render_email(cfg, _snapshot(), _narrative(), NEWS, tier="self")
        assert "<table" in html
        for banned in ("display:flex", "display:grid", "@media"):
            assert banned not in html

    def test_bcc_list_never_appears_in_body(self, cfg):
        _, html, text = render_email(cfg, _snapshot(), _narrative(), NEWS, tier="full")
        assert "bank.com" not in html and "bank.com" not in text

    def test_unsubscribe_and_attribution_present(self, cfg):
        _, html, text = render_email(cfg, _snapshot(), _narrative(), NEWS, tier="self")
        assert "unsubscribe" in html and "unsubscribe" in text
        assert cfg.email.sender_name in html

    def test_byline_sits_under_the_week_ending_line(self, cfg):
        _, html, text = render_email(cfg, _snapshot(), _narrative(), NEWS, tier="self")
        assert f"by {cfg.email.byline}" in html
        assert html.index("WEEK ENDING") < html.index(f"by {cfg.email.byline}")
        assert f"by {cfg.email.byline}" in text

    def test_footer_states_the_close_date_actually_used(self, cfg):
        # An after-the-close Friday run may still carry Thursday's official
        # prints, so the note says which closes it has.
        _, html, _ = render_email(cfg, _snapshot(), _narrative(), NEWS, tier="self")
        assert "official closes through" in html

    def test_removal_line_degrades_without_a_contact(self, cfg, monkeypatch):
        monkeypatch.delenv("EMAIL_REPLY_TO", raising=False)
        monkeypatch.delenv("OWNER_EMAIL", raising=False)
        _, html, _ = render_email(cfg, _snapshot(), _narrative(), NEWS, tier="self")
        assert "reply to this email" in html
        assert "to .</div>" not in html

    def test_empty_news_feed_states_it_rather_than_padding(self, cfg):
        quiet = NewsBundle(items=[], available=False)
        n = _narrative()
        n.news_intro = None
        _, html, _ = render_email(cfg, _snapshot(), n, quiet, tier="self")
        assert "News feed unavailable this run." in html

    def test_degraded_banner_and_subject(self, cfg):
        snap = _snapshot()
        snap.health.degraded = True
        snap.health.reasons = ["critical fields missing: goc_10y"]
        subject, html, _ = render_email(cfg, snap, _narrative(), NEWS, tier="self")
        assert subject.startswith("[DEGRADED]") and "Degraded run" in html

    def test_what_to_watch_lists_calendar(self, cfg):
        news = NewsBundle(items=[], calendar=[
            CalendarItem(time_et="08:30", item="Canada GDP", consensus="0.2%")])
        _, html, text = render_email(cfg, _snapshot(), _narrative(), news, tier="self")
        assert "What to watch" in html
        assert "08:30 ET, Canada GDP" in text and "consensus 0.2%" in text


class TestEnvOverride:
    """An unset Actions variable arrives as "", which broke a live run."""

    def test_blank_falls_back_to_config(self, monkeypatch):
        from marketbrief.config import env_override
        monkeypatch.setenv("MODEL", "")
        assert env_override("MODEL", "claude-opus-5") == "claude-opus-5"

    def test_whitespace_falls_back_to_config(self, monkeypatch):
        from marketbrief.config import env_override
        monkeypatch.setenv("MODEL", "   ")
        assert env_override("MODEL", "claude-opus-5") == "claude-opus-5"

    def test_absent_falls_back_to_config(self, monkeypatch):
        from marketbrief.config import env_override
        monkeypatch.delenv("MODEL", raising=False)
        assert env_override("MODEL", "claude-opus-5") == "claude-opus-5"

    def test_a_real_value_wins_and_is_stripped(self, monkeypatch):
        from marketbrief.config import env_override
        monkeypatch.setenv("MODEL", "  claude-sonnet-5 ")
        assert env_override("MODEL", "claude-opus-5") == "claude-sonnet-5"

    def test_recipient_tier_blank_does_not_become_an_invalid_tier(self, monkeypatch):
        from marketbrief.config import env_override, load_config
        monkeypatch.setenv("RECIPIENT_TIER", "")
        assert env_override("RECIPIENT_TIER", load_config().run.recipient_tier) == "self"


class TestIdempotencyKey:
    """A send must dedupe across both clocks; a preview must be repeatable."""

    def test_send_key_is_stable_across_runs(self, monkeypatch):
        from datetime import date
        from marketbrief.runner import _idempotency_key
        monkeypatch.setenv("GITHUB_RUN_ID", "111")
        first = _idempotency_key("send", date(2026, 12, 18))
        monkeypatch.setenv("GITHUB_RUN_ID", "222")
        assert _idempotency_key("send", date(2026, 12, 18)) == first

    def test_preview_key_differs_per_run(self, monkeypatch):
        from datetime import date
        from marketbrief.runner import _idempotency_key
        monkeypatch.setenv("GITHUB_RUN_ID", "111")
        first = _idempotency_key("preview", date(2026, 12, 18))
        monkeypatch.setenv("GITHUB_RUN_ID", "222")
        assert _idempotency_key("preview", date(2026, 12, 18)) != first

    def test_preview_key_unique_without_a_run_id(self, monkeypatch):
        from datetime import date
        from marketbrief.runner import _idempotency_key
        monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
        d = date(2026, 12, 18)
        assert _idempotency_key("preview", d) != _idempotency_key("preview", d)

    def test_send_key_changes_with_the_week(self):
        from datetime import date
        from marketbrief.runner import _idempotency_key
        assert (_idempotency_key("send", date(2026, 12, 18))
                != _idempotency_key("send", date(2026, 12, 25)))
