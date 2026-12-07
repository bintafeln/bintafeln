"""Schmuck in der Ecke (ADR 0260): Klick zeigt den Gruß, danach verschwindet alles."""

from playwright.sync_api import expect


def test_gesteck_gruesst_und_verschwindet(angemeldet, admin):
    seite = angemeldet(admin)
    seite.goto("/?schmuck=advent")
    figur = seite.locator(".schmuck-figur")
    expect(figur).to_be_visible()
    gruss = seite.get_by_text("Schöne Weihnachtszeit")
    expect(gruss).to_be_hidden()
    figur.click()
    expect(gruss).to_be_visible()
    expect(gruss).to_be_hidden(timeout=10_000)
    expect(figur).to_be_hidden()


def test_osterei(angemeldet, admin):
    seite = angemeldet(admin)
    seite.goto("/?schmuck=ostern")
    seite.locator(".schmuck-figur").click()
    expect(seite.get_by_text("Schöne Ostertage")).to_be_visible()
