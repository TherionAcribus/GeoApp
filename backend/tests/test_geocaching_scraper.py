import logging
from datetime import datetime

import pytest
import requests

from gc_backend.geocaches.scraper import GeocachingScraper, infer_gc_date_order, parse_gc_date


LISTING_MARKERS = '<span id="ctl00_ContentBody_CacheName">7-POLYGLOTTE</span><span id="uxLatLon">N 48° 51.400 E 002° 21.050</span>'


def _valid_listing(html: str) -> str:
    """Complète un fragment synthétique avec le marqueur d'un vrai listing."""
    return html.replace('<h1>', LISTING_MARKERS + '<h1>', 1)


class _FakeResponse:
    def __init__(self, text: str, status_code: int = 200, headers: dict | None = None) -> None:
        self.text = text
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f'{self.status_code} Error', response=self)
        return None


class _FakeSession:
    def __init__(self, html: str) -> None:
        self.html = html

    def get(self, url: str, timeout: int) -> _FakeResponse:
        return _FakeResponse(self.html)


def _scrape_raw_html(html: str):
    scraper = GeocachingScraper(session=_FakeSession(html))
    return scraper.scrape('GCB0ABT')


def _scrape_html(html: str):
    return _scrape_raw_html(_valid_listing(html))


@pytest.mark.parametrize('order', ('day-first', 'month-first'))
def test_parse_gc_date_reads_iso_dates_independently_of_the_order(order):
    assert parse_gc_date('2026-08-24', order) == datetime(2026, 8, 24)


def test_parse_gc_date_reads_an_unambiguous_day_first_slash_date():
    assert parse_gc_date('24/08/2026', 'day-first') == datetime(2026, 8, 24)


def test_parse_gc_date_reads_an_unambiguous_month_first_slash_date():
    assert parse_gc_date('08/24/2026', 'month-first') == datetime(2026, 8, 24)


def test_parse_gc_date_uses_the_given_order_for_an_ambiguous_slash_date():
    assert parse_gc_date('04/05/2026', 'day-first') == datetime(2026, 5, 4)
    assert parse_gc_date('04/05/2026', 'month-first') == datetime(2026, 4, 5)


@pytest.mark.parametrize('order', ('day-first', 'month-first'))
def test_parse_gc_date_rejects_an_impossible_date_instead_of_raising(order):
    assert parse_gc_date('31/02/2026', order) is None


def test_parse_gc_date_returns_none_without_a_date():
    assert parse_gc_date('aucune date ici', 'day-first') is None
    assert parse_gc_date(None, 'day-first') is None


def test_infer_gc_date_order_uses_an_unambiguous_date_in_the_first_text():
    assert infer_gc_date_order('Hidden: 24/08/2026', 'Logged on: 04/05/2026') == 'day-first'


def test_infer_gc_date_order_uses_an_unambiguous_date_in_a_later_text():
    assert infer_gc_date_order('Hidden: 04/05/2026', 'Logged on: 08/24/2026') == 'month-first'


def test_infer_gc_date_order_defaults_to_day_first_when_everything_is_ambiguous():
    assert infer_gc_date_order('Hidden: 03/04/2021', 'Logged on: 04/05/2026') == 'day-first'


def test_infer_gc_date_order_defaults_to_day_first_without_usable_input():
    assert infer_gc_date_order(None, '') == 'day-first'


def test_scraper_rejects_a_signin_page_instead_of_scraping_it_as_a_listing():
    signin_html = """
    <html><body>
        <h1>Sign in</h1>
        <form action="/account/signin" method="post">
            <input type="password" name="Password" />
        </form>
    </body></html>
    """

    with pytest.raises(LookupError, match='gc_login_required'):
        _scrape_raw_html(signin_html)


def test_scraper_does_not_confuse_a_lone_password_input_with_an_expired_session():
    html = """
    <html><body>
        <h1>Formulaire quelconque</h1>
        <input type="password" name="Password" />
    </body></html>
    """

    with pytest.raises(LookupError, match='gc_not_a_listing'):
        _scrape_raw_html(html)


def test_scraper_rejects_a_premium_only_truncated_listing():
    premium_html = """
    <html><body>
        <span id="ctl00_ContentBody_CacheName">Une cache premium</span>
        <div>Premium Member Only</div>
    </body></html>
    """

    with pytest.raises(LookupError, match='gc_premium_only'):
        _scrape_raw_html(premium_html)


def test_scraper_rejects_a_truncated_listing_even_without_the_premium_wording():
    """Le nom seul sans aucun marqueur structurel = page tronquée, quel que soit le texte."""
    truncated_html = """
    <html><body>
        <span id="ctl00_ContentBody_CacheName">Une cache premium</span>
        <p>Upgrade your account to view this cache.</p>
    </body></html>
    """

    with pytest.raises(LookupError, match='gc_not_a_listing'):
        _scrape_raw_html(truncated_html)


def test_scraper_rejects_a_generic_error_page():
    with pytest.raises(LookupError, match='gc_not_a_listing'):
        _scrape_raw_html('<html><body><h1>Oups</h1></body></html>')


def test_scraper_accepts_a_listing_identified_only_by_its_gc_code():
    scraped = _scrape_raw_html(
        """
        <html><body>
            <h1>7-POLYGLOTTE</h1>
            <ul class="ul__cache-details unstyled"><li class="li__gccode">GCB0ABT</li></ul>
        </body></html>
        """
    )

    assert scraped.name == '7-POLYGLOTTE'


def test_scraper_extracts_cache_type_from_current_cache_details_layout():
    scraped = _scrape_html(
        """
        <html>
            <body>
                <h1>7-POLYGLOTTE</h1>
                <ul class="ul__cache-details unstyled">
                    <li class="li__cache-icon">
                        <svg class="icon cache-icon" role="presentation">
                            <use xlink:href="/app/ui-icons/sprites/cache-types.svg#icon-8" />
                        </svg>
                    </li>
                    <li class="li__cache-type">
                        Mystery
                    </li>
                    <li class="li__gccode">GCB0ABT</li>
                </ul>
            </body>
        </html>
        """
    )

    assert scraped.type == 'Mystery'


def test_scraper_extracts_cache_type_from_geocaching_type_icon_when_text_is_missing():
    scraped = _scrape_html(
        """
        <html>
            <head>
                <meta property="og:image" content="https://www.geocaching.com/images/facebook/wpttypes/8.png" />
            </head>
            <body>
                <h1>7-POLYGLOTTE</h1>
            </body>
        </html>
        """
    )

    assert scraped.type == 'Mystery'


# Difficulté / terrain
# ─────────────────────────────────────────────────────────────────────────────


def test_scraper_difficulty_terrain_container_wins_over_text_labels():
    """L'id ASP.NET diffTerr est stable ; les labels peuvent accrocher une image piège."""
    scraped = _scrape_html(
        """
        <html><body>
            <h1>7-POLYGLOTTE</h1>
            <div id="ctl00_ContentBody_diffTerr">
                <dl><dd><img src="/images/difficulty.png" alt="3.5 out of 5" /></dd></dl>
                <dl><dd><img src="/images/terrain.png" alt="2 out of 5" /></dd></dl>
            </div>
            <div>difficulty: <img src="/images/trap.png" alt="5 out of 5" /></div>
        </body></html>
        """
    )

    assert scraped.difficulty == 3.5
    assert scraped.terrain == 2.0


def test_scraper_extracts_difficulty_and_terrain_from_diffterr_alone():
    scraped = _scrape_html(
        """
        <html><body>
            <h1>7-POLYGLOTTE</h1>
            <div id="ctl00_ContentBody_diffTerr">
                <dl><dd><img src="/images/difficulty.png" alt="4 out of 5" /></dd></dl>
                <dl><dd><img src="/images/terrain.png" alt="1.5 out of 5" /></dd></dl>
            </div>
        </body></html>
        """
    )

    assert scraped.difficulty == 4.0
    assert scraped.terrain == 1.5


def test_scraper_extracts_difficulty_and_terrain_from_text_labels_without_diffterr():
    scraped = _scrape_html(
        """
        <html><body>
            <h1>7-POLYGLOTTE</h1>
            <div>difficulty: <img src="/images/difficulty.png" alt="4.5 out of 5" /></div>
            <div>terrain: <img src="/images/terrain.png" alt="2.5 out of 5" /></div>
        </body></html>
        """
    )

    assert scraped.difficulty == 4.5
    assert scraped.terrain == 2.5


def test_scraper_extracts_difficulty_and_terrain_from_new_format_fallback():
    scraped = _scrape_html(
        """
        <html><body>
            <h1>7-POLYGLOTTE</h1>
            <span data-testid="difficulty">Difficulty 3.5 / 5</span>
            <span data-testid="terrain">Terrain 2 / 5</span>
        </body></html>
        """
    )

    assert scraped.difficulty == 3.5
    assert scraped.terrain == 2.0


def test_scraper_completes_a_missing_diffterr_field_from_text_labels():
    scraped = _scrape_html(
        """
        <html><body>
            <h1>7-POLYGLOTTE</h1>
            <div id="ctl00_ContentBody_diffTerr">
                <dl><dd><img src="/images/difficulty.png" alt="3 out of 5" /></dd></dl>
            </div>
            <div>terrain: <img src="/images/terrain.png" alt="1.5 out of 5" /></div>
        </body></html>
        """
    )

    assert scraped.difficulty == 3.0
    assert scraped.terrain == 1.5


def test_scraper_leaves_difficulty_and_terrain_unknown_without_any_source():
    scraped = _scrape_html('<html><body><h1>7-POLYGLOTTE</h1></body></html>')

    assert scraped.difficulty is None
    assert scraped.terrain is None


def _found_status_html(img_src: str, log_text: str, log_date: str = '08/24/2026') -> str:
    """Bandeau « FoundStatus » tel que rendu dans la colonne de droite du listing."""
    return f"""
    <html>
        <body>
            <h1>7-POLYGLOTTE</h1>
            <div class="CacheDetailNavigation NoPrint">
                <div id="ctl00_ContentBody_GeoNav_foundStatus" class="FoundStatus">
                    <img src="{img_src}" id="ctl00_ContentBody_GeoNav_logTypeImage" alt="" />
                    <p>
                        <strong id="ctl00_ContentBody_GeoNav_logText">{log_text}</strong>
                        <small id="ctl00_ContentBody_GeoNav_logDate">
                            <a href="/seek/log.aspx?LUID=x">Logged on: {log_date}</a>
                        </small>
                    </p>
                </div>
            </div>
        </body>
    </html>
    """


def _found_status_with_hidden_html(hidden_date: str, log_date: str = '04/05/2026') -> str:
    """Listing minimal avec la date de placement et le bandeau FoundStatus."""
    return _found_status_html('/images/logtypes/48/2.png', 'Found It!', log_date).replace(
        '<h1>7-POLYGLOTTE</h1>',
        f'<h1>7-POLYGLOTTE</h1><div id="ctl00_ContentBody_mcd2">Hidden: {hidden_date}</div>',
        1,
    )


def test_scraper_extracts_the_exact_found_date_from_the_english_label():
    scraped = _scrape_html(_found_status_html('/images/logtypes/48/2.png', 'Found It!'))

    assert scraped.found is True
    assert scraped.found_date == datetime(2026, 8, 24)


def test_scraper_extracts_found_date_without_relying_on_the_english_label():
    html = _found_status_html('/images/logtypes/48/2.png', 'Trouvée !').replace(
        'Logged on:', 'Trouvée le :'
    )

    scraped = _scrape_html(html)

    assert scraped.found is True
    assert scraped.found_date == datetime(2026, 8, 24)


def test_scraper_infers_day_first_from_the_hidden_date_for_an_ambiguous_found_date():
    scraped = _scrape_html(_found_status_with_hidden_html('25/03/2021'))

    assert scraped.placed_at == datetime(2021, 3, 25)
    assert scraped.found_date == datetime(2026, 5, 4)


def test_scraper_infers_month_first_from_the_hidden_date_for_an_ambiguous_found_date():
    scraped = _scrape_html(_found_status_with_hidden_html('03/25/2021'))

    assert scraped.placed_at == datetime(2021, 3, 25)
    assert scraped.found_date == datetime(2026, 4, 5)


def test_scraper_applies_the_day_first_default_consistently_when_all_dates_are_ambiguous():
    scraped = _scrape_html(_found_status_with_hidden_html('03/04/2021'))

    assert scraped.placed_at == datetime(2021, 4, 3)
    assert scraped.found_date == datetime(2026, 5, 4)


def test_scraper_detects_found_from_log_type_icon_whatever_the_interface_language():
    """Le libellé est traduit selon la langue du compte, l'id du type de log non."""
    for label in ('Found It!', 'Trouvée !', 'Gefunden!'):
        scraped = _scrape_html(_found_status_html('/images/logtypes/48/2.png', label))
        assert scraped.found is True, label
        assert scraped.found_date is not None, label


def test_scraper_counts_attended_and_webcam_logs_as_found():
    for type_id in (10, 11):
        scraped = _scrape_html(
            _found_status_html(f'/images/logtypes/48/{type_id}.png', 'Attended')
        )
        assert scraped.found is True, type_id


def test_scraper_does_not_report_found_for_a_did_not_find_log():
    scraped = _scrape_html(_found_status_html('/images/logtypes/48/3.png', "Didn't find it"))
    assert scraped.found is False
    assert scraped.found_date is None


def test_scraper_leaves_found_unknown_when_the_banner_is_absent():
    """Bandeau absent : cache non trouvée, ou page servie sans session connectée."""
    scraped = _scrape_html('<html><body><h1>7-POLYGLOTTE</h1></body></html>')
    assert scraped.found is None


# Attributs
# ─────────────────────────────────────────────────────────────────────────────


def _attributes_listing(attributes_html: str) -> str:
    return f"""
    <html><body>
        <h1>7-POLYGLOTTE</h1>
        {attributes_html}
    </body></html>
    """


def test_scraper_attribute_filename_suffix_decides_the_sign():
    scraped = _scrape_html(_attributes_listing(
        """
        <div id="ctl00_ContentBody_AttributesDiv">
            <img src="/images/attributes/dogs-no.png" title="Dogs" />
            <img src="/images/attributes/flashlight-yes.png" title="Flashlight" />
        </div>
        """
    ))

    attributes = {attribute['name']: attribute for attribute in scraped.attributes}
    assert attributes['Dogs']['is_negative'] is True
    assert attributes['Flashlight']['is_negative'] is False


@pytest.mark.parametrize('filename', ('UV-no.png', 'UV-NO.PNG'))
def test_scraper_attribute_filename_suffix_is_case_insensitive(filename):
    scraped = _scrape_html(_attributes_listing(
        f"""
        <div id="ctl00_ContentBody_AttributesDiv">
            <img src="/images/attributes/{filename}" title="UV" />
        </div>
        """
    ))

    assert scraped.attributes[0]['is_negative'] is True


@pytest.mark.parametrize(('title', 'expected'), (
    ('Bicycles: no', True),
    ('Bicycles: yes', False),
))
def test_scraper_attribute_text_fallback_uses_the_value_after_the_colon(title, expected):
    scraped = _scrape_html(_attributes_listing(
        f"""
        <div id="ctl00_ContentBody_AttributesDiv">
            <img src="/images/attributes/bicycles.png" title="{title}" />
        </div>
        """
    ))

    assert scraped.attributes[0]['name'] == 'Bicycles'
    assert scraped.attributes[0]['is_negative'] is expected


@pytest.mark.parametrize('title', (
    'Snowshoes recommended: yes',
    'Snowshoes: noted',
))
def test_scraper_attribute_text_fallback_does_not_match_no_inside_a_word(title):
    scraped = _scrape_html(_attributes_listing(
        f"""
        <div id="ctl00_ContentBody_AttributesDiv">
            <img src="/images/attributes/snowshoes.png" title="{title}" />
        </div>
        """
    ))

    assert scraped.attributes[0]['is_negative'] is False


def test_scraper_attribute_filename_suffix_wins_over_the_text():
    scraped = _scrape_html(_attributes_listing(
        """
        <div id="ctl00_ContentBody_AttributesDiv">
            <img src="/images/attributes/xyz-no.png" title="Xyz: yes" />
        </div>
        """
    ))

    assert scraped.attributes[0]['name'] == 'Xyz'
    assert scraped.attributes[0]['is_negative'] is True


def test_scraper_prefers_the_specific_attributes_container_over_a_generic_widget_body():
    scraped = _scrape_html(_attributes_listing(
        """
        <div class="WidgetBody">
            <img src="/images/wpttypes/tb.png" title="Travel Bug" />
        </div>
        <div id="ctl00_ContentBody_AttributesDiv">
            <img src="/images/attributes/dogs-yes.png" title="Dogs" />
        </div>
        """
    ))

    assert [attribute['name'] for attribute in scraped.attributes] == ['Dogs']


def test_scraper_falls_back_to_attribute_images_anywhere_in_the_page():
    scraped = _scrape_html(_attributes_listing(
        """
        <section class="unrelated-layout">
            <img src="/images/attributes/flashlight-yes.png" title="Flashlight" />
        </section>
        """
    ))

    assert [attribute['name'] for attribute in scraped.attributes] == ['Flashlight']
    assert scraped.attributes[0]['is_negative'] is False


def test_scraper_deduplicates_the_same_attribute_icon():
    scraped = _scrape_html(_attributes_listing(
        """
        <div id="ctl00_ContentBody_AttributesDiv">
            <img src="/images/attributes/dogs-yes.png" title="Dogs" />
            <img src="/images/attributes/dogs-yes.png" title="Dogs" />
        </div>
        """
    ))

    assert scraped.attributes == [
        {'name': 'Dogs', 'is_negative': False, 'base_filename': 'dogs-yes'}
    ]


def test_scraper_attributes_keep_their_legacy_name_cleanup_and_blank_exclusion():
    scraped = _scrape_html(_attributes_listing(
        """
        <div id="ctl00_ContentBody_AttributesDiv">
            <img src="/images/attributes/blank.png" title="blank" />
            <img src="/images/attributes/dogs.png" title="Dogs: yes" />
        </div>
        """
    ))

    assert scraped.attributes == [
        {'name': 'Dogs', 'is_negative': False, 'base_filename': 'dogs'}
    ]


def _owner_block_html(owner_block: str) -> str:
    return f"""
    <html>
        <body>
            <h1>7-POLYGLOTTE</h1>
            {owner_block}
        </body>
    </html>
    """


OWNER_GUID = 'e4c9aa12-6aa4-48f8-9e2a-8b69040ae285'


def test_scraper_extracts_owner_guid_from_the_message_owner_link():
    scraped = _scrape_html(_owner_block_html(
        f"""
        <div id="ctl00_ContentBody_mcd1">
            A cache by <a href="https://www.geocaching.com/p/?guid={OWNER_GUID}&amp;wid=8e82a0c4-2784-4d87-88b4-3cffbc2a0225&amp;ds=2">reikja</a>
            <span class="message__owner">
                <a id="lnkMessageOwner" href="/account/messagecenter?recipientId={OWNER_GUID}&amp;gcCode=GC890F8">Message this owner</a>
            </span>
        </div>
        """
    ))

    assert scraped.owner == 'reikja'
    assert scraped.owner_guid == OWNER_GUID


def test_scraper_falls_back_on_the_profile_link_when_messaging_is_unavailable():
    """Certains listings n'affichent pas « Message this owner » : reste le lien de profil."""
    scraped = _scrape_html(_owner_block_html(
        f"""
        <div id="ctl00_ContentBody_mcd1">
            A cache by <a href="/p/?guid={OWNER_GUID}">reikja</a>
        </div>
        """
    ))

    assert scraped.owner_guid == OWNER_GUID


def test_scraper_ignores_profile_links_outside_the_owner_block():
    """Les auteurs de logs ont aussi des liens /p/?guid= : ils ne sont pas le proprietaire."""
    scraped = _scrape_html(_owner_block_html(
        f"""
        <div id="ctl00_ContentBody_mcd1">A cache by <span>reikja</span></div>
        <a href="/p/?guid={OWNER_GUID}">un autre joueur</a>
        """
    ))

    assert scraped.owner_guid is None


def test_scraper_rejects_a_malformed_guid():
    scraped = _scrape_html(_owner_block_html(
        """
        <div id="ctl00_ContentBody_mcd1">
            A cache by <a href="/p/?guid=not-a-guid">reikja</a>
        </div>
        """
    ))

    assert scraped.owner_guid is None


def _find_counts_html(counters: str) -> str:
    return f"""
        <html>
            <body>
                <h1>7-POLYGLOTTE</h1>
                <ul class="ul__cache-details unstyled">
                    <li class="li__gccode">GCB0ABT</li>
                </ul>
                <span id="ctl00_ContentBody_lblFindCounts">
                    <p class="NoBottomSpacing">{counters}</p>
                </span>
            </body>
        </html>
    """


def test_scraper_reads_finds_count_from_log_type_counters():
    scraped = _scrape_html(_find_counts_html(
        '<img src="/images/logtypes/2.png" alt="Found it" title="Found it">165&nbsp;&nbsp;'
        '<img src="/images/logtypes/3.png" alt="Didn\'t find it" title="Didn\'t find it">4&nbsp;&nbsp;'
        '<img src="/images/logtypes/4.png" alt="Write note" title="Write note">2&nbsp;'
    ))

    assert scraped.finds_count == 165


def test_scraper_sums_find_like_log_types():
    """Un event compte ses « Attended », une webcam ses photos : même dénominateur."""
    scraped = _scrape_html(_find_counts_html(
        '<img src="/images/logtypes/10.png" alt="Attended" title="Attended">37&nbsp;&nbsp;'
        '<img src="/images/logtypes/11.png" alt="Webcam Photo Taken" title="Webcam Photo Taken">3&nbsp;&nbsp;'
        '<img src="/images/logtypes/9.png" alt="Will Attend" title="Will Attend">12&nbsp;'
    ))

    assert scraped.finds_count == 40


def test_scraper_handles_thousands_separator_in_counters():
    scraped = _scrape_html(_find_counts_html(
        '<img src="/images/logtypes/2.png" alt="Found it" title="Found it">1,234&nbsp;'
    ))

    assert scraped.finds_count == 1234


def test_scraper_leaves_finds_count_unknown_without_counters():
    """Pas de compteurs sur la page : `None`, pas 0, pour ne pas figer un 0 % faux."""
    scraped = _scrape_html(
        """
        <html><body>
            <h1>7-POLYGLOTTE</h1>
            <ul class="ul__cache-details unstyled"><li class="li__gccode">GCB0ABT</li></ul>
        </body></html>
        """
    )

    assert scraped.finds_count is None


def test_scraper_still_detects_archived_cache_while_counting_finds():
    scraped = _scrape_html(_find_counts_html(
        '<img src="/images/logtypes/2.png" alt="Found it" title="Found it">12&nbsp;&nbsp;'
        '<img src="/images/logtypes/5.png" alt="Archive" title="Archive">1&nbsp;'
    ))

    assert scraped.status == 'archived'
    assert scraped.finds_count == 12


def test_scraper_keeps_description_content_moved_after_legacy_span():
    """Les tableaux invalides d'un listing peuvent fermer le span avant les questions."""
    scraped = _scrape_html(
        """
        <html><body>
            <h1>Une longue EarthCache</h1>
            <div class="CacheDetailDescription">
                <span id="ctl00_ContentBody_LongDescription">
                    <p>Contexte géologique avant les tableaux.</p>
                    <table><tr><td>Brèche</td></tr></table>
                </span>
                <table><tr><td>Conglomérat et matrice calcaire.</td></tr></table>
                <p>Pour valider cette EarthCache, répondez aux questions suivantes :</p>
                <ol>
                    <li>Pourquoi trouve-t-on plusieurs types de galets ?</li>
                    <li>Décrivez la surface du conglomérat observé.</li>
                </ol>
            </div>
            <div id="div_hint">Aucun indice</div>
        </body></html>
        """
    )

    assert 'Contexte géologique' in scraped.description_raw
    assert 'Conglomérat et matrice calcaire' in scraped.description_raw
    assert 'Pourquoi trouve-t-on plusieurs types de galets' in scraped.description_raw
    assert 'Décrivez la surface du conglomérat observé' in scraped.description_raw
    assert 'Aucun indice' not in scraped.description_raw


def test_scraper_keeps_normal_long_description_without_hint_boundary():
    scraped = _scrape_html(
        """
        <html><body>
            <h1>EarthCache simple</h1>
            <span id="ctl00_ContentBody_LongDescription">
                <p>Description complète et question finale ?</p>
            </span>
        </body></html>
        """
    )

    assert 'Description complète et question finale ?' in scraped.description_raw


# Diagnostic de complétude du scraping
# ─────────────────────────────────────────────────────────────────────────────


def _complete_critical_listing_html(coordinates_html: str | None = None) -> str:
    """Listing synthétique dont tous les champs critiques sont extractibles."""
    if coordinates_html is None:
        coordinates_html = '<span id="uxLatLon">N 48° 51.400 E 002° 21.050</span>'
    return f"""
    <html><body>
        <span id="ctl00_ContentBody_CacheName">7-POLYGLOTTE</span>
        {coordinates_html}
        <ul class="ul__cache-details unstyled">
            <li class="li__cache-type">Mystery</li>
            <li class="li__gccode">GCB0ABT</li>
        </ul>
        <div id="ctl00_ContentBody_mcd1">
            A cache by <a href="/p/?guid={OWNER_GUID}">reikja</a>
        </div>
        <div id="ctl00_ContentBody_diffTerr">
            <dl><dd><img src="/images/difficulty.png" alt="3.5 out of 5" /></dd></dl>
            <dl><dd><img src="/images/terrain.png" alt="2 out of 5" /></dd></dl>
        </div>
        <span id="ctl00_ContentBody_LongDescription">
            <p>Description complète de la cache.</p>
        </span>
        <div id="div_hint">Sous un rocher</div>
    </body></html>
    """


def _warning_records(caplog):
    return [record for record in caplog.records if record.levelno >= logging.WARNING]


def test_scraper_complete_listing_emits_no_warning(caplog):
    with caplog.at_level(logging.WARNING, logger='gc_backend.geocaches.scraper'):
        _scrape_raw_html(_complete_critical_listing_html())

    assert _warning_records(caplog) == []


def test_scraper_missing_coordinates_emit_exactly_one_summary_warning(caplog):
    html = _complete_critical_listing_html(coordinates_html='')

    with caplog.at_level(logging.WARNING, logger='gc_backend.geocaches.scraper'):
        _scrape_raw_html(html)

    warnings = _warning_records(caplog)
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert 'champs critiques non extraits' in message
    assert 'coordonnées' in message
    assert 'GCB0ABT' in message


def test_scraper_skeletal_listing_lists_several_missing_fields_in_one_warning(caplog):
    skeletal_html = """
    <html><body>
        <ul class="ul__cache-details unstyled"><li class="li__gccode">GCB0ABT</li></ul>
    </body></html>
    """

    with caplog.at_level(logging.WARNING, logger='gc_backend.geocaches.scraper'):
        _scrape_raw_html(skeletal_html)

    warnings = _warning_records(caplog)
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert 'champs critiques non extraits' in message
    assert 'coordonnées' in message
    assert 'difficulté' in message


def test_scraper_malformed_user_defined_coords_are_debug_logged_without_crashing(caplog):
    html = _complete_critical_listing_html().replace(
        '</body>',
        '<script>userDefinedCoords = {"newLatLng":[abc,def],"oldLatLng":[48.8,2.3],"isUserDefined":true};</script></body>',
        1,
    )

    with caplog.at_level(logging.DEBUG, logger='gc_backend.geocaches.scraper'):
        scraped = _scrape_raw_html(html)

    assert scraped.latitude is not None
    assert scraped.longitude is not None
    assert any(
        record.levelno == logging.DEBUG
        and 'GCB0ABT' in record.getMessage()
        and 'userDefinedCoords' in record.getMessage()
        and 'newLatLng' in record.getMessage()
        for record in caplog.records
    )


class _ScriptedSession:
    """Répond dans l'ordre les éléments du script : soit _FakeResponse, soit une exception à lever."""

    def __init__(self, script) -> None:
        self.script = list(script)
        self.calls = 0
        self.timeouts = []

    def get(self, url, timeout=None):
        self.calls += 1
        self.timeouts.append(timeout)
        outcome = self.script.pop(0) if self.script else _FakeResponse('<html></html>')
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _fetch_scraper(script):
    """Scraper sur session scriptée, avec un sommeil factice qui enregistre les durées."""
    session = _ScriptedSession(script)
    sleeps = []
    scraper = GeocachingScraper(session=session, sleep=sleeps.append)
    return scraper, session, sleeps


def test_fetch_succeeds_on_first_attempt_without_any_sleep():
    scraper, session, sleeps = _fetch_scraper([_FakeResponse('<html>listing</html>')])

    assert scraper.fetch_listing_html('GCB0ABT') == '<html>listing</html>'
    assert session.calls == 1
    assert sleeps == []


def test_fetch_retries_after_a_timeout_and_widens_the_timeout():
    scraper, session, sleeps = _fetch_scraper(
        [requests.exceptions.Timeout(), _FakeResponse('<html>listing</html>')]
    )

    assert scraper.fetch_listing_html('GCB0ABT') == '<html>listing</html>'
    assert session.calls == 2
    assert sleeps == [1]
    first_read_timeout = session.timeouts[0][1]
    second_read_timeout = session.timeouts[1][1]
    assert second_read_timeout > first_read_timeout


def test_fetch_raises_gc_timeout_after_three_timeouts_without_sleeping_after_the_last():
    scraper, session, sleeps = _fetch_scraper(
        [requests.exceptions.Timeout(), requests.exceptions.Timeout(), requests.exceptions.Timeout()]
    )

    with pytest.raises(LookupError, match='gc_timeout'):
        scraper.fetch_listing_html('GCB0ABT')
    assert session.calls == 3
    assert sleeps == [1, 4]


def test_fetch_retries_after_a_connection_error():
    scraper, session, sleeps = _fetch_scraper(
        [requests.exceptions.ConnectionError(), _FakeResponse('<html>listing</html>')]
    )

    assert scraper.fetch_listing_html('GCB0ABT') == '<html>listing</html>'
    assert session.calls == 2
    assert sleeps == [1]


def test_fetch_reraises_a_persistent_connection_error():
    scraper, session, sleeps = _fetch_scraper(
        [requests.exceptions.ConnectionError()] * 3
    )

    with pytest.raises(requests.exceptions.ConnectionError):
        scraper.fetch_listing_html('GCB0ABT')
    assert session.calls == 3


def test_fetch_honours_retry_after_header_on_rate_limit():
    scraper, session, sleeps = _fetch_scraper([
        _FakeResponse('slow down', status_code=429, headers={'Retry-After': '2'}),
        _FakeResponse('<html>listing</html>'),
    ])

    assert scraper.fetch_listing_html('GCB0ABT') == '<html>listing</html>'
    assert session.calls == 2
    assert sleeps == [2]


def test_fetch_raises_gc_rate_limited_when_rate_limit_persists():
    scraper, session, sleeps = _fetch_scraper(
        [_FakeResponse('slow down', status_code=429)] * 3
    )

    with pytest.raises(LookupError, match='gc_rate_limited'):
        scraper.fetch_listing_html('GCB0ABT')
    assert session.calls == 3


def test_fetch_gives_up_immediately_when_retry_after_is_too_long():
    scraper, session, sleeps = _fetch_scraper([
        _FakeResponse('slow down', status_code=429, headers={'Retry-After': '120'}),
    ])

    with pytest.raises(LookupError, match='gc_rate_limited'):
        scraper.fetch_listing_html('GCB0ABT')
    assert session.calls == 1
    assert sleeps == []


def test_fetch_retries_after_a_server_error():
    scraper, session, sleeps = _fetch_scraper([
        _FakeResponse('oops', status_code=503),
        _FakeResponse('<html>listing</html>'),
    ])

    assert scraper.fetch_listing_html('GCB0ABT') == '<html>listing</html>'
    assert session.calls == 2
    assert sleeps == [1]


def test_fetch_raises_http_error_when_server_error_persists():
    scraper, session, sleeps = _fetch_scraper(
        [_FakeResponse('oops', status_code=500)] * 3
    )

    with pytest.raises(requests.exceptions.HTTPError):
        scraper.fetch_listing_html('GCB0ABT')
    assert session.calls == 3


def test_fetch_raises_gc_not_found_immediately_on_404():
    scraper, session, sleeps = _fetch_scraper([
        _FakeResponse('not found', status_code=404),
    ])

    with pytest.raises(LookupError, match='gc_not_found'):
        scraper.fetch_listing_html('GCB0ABT')
    assert session.calls == 1
    assert sleeps == []


def test_fetch_raises_http_error_immediately_on_403():
    scraper, session, sleeps = _fetch_scraper([
        _FakeResponse('forbidden', status_code=403),
    ])

    with pytest.raises(requests.exceptions.HTTPError):
        scraper.fetch_listing_html('GCB0ABT')
    assert session.calls == 1
    assert sleeps == []


# Images du listing (description + galerie)
# ─────────────────────────────────────────────────────────────────────────────


def _images_listing(description_inner: str = '', gallery_inner: str = '') -> str:
    """Listing synthétique avec description et galerie ``CachePageImages``."""
    gallery = f'<div class="CachePageImages">{gallery_inner}</div>' if gallery_inner else ''
    return f"""
    <html><body>
        <h1>7-POLYGLOTTE</h1>
        <span id="ctl00_ContentBody_LongDescription">
            <p>Description de la cache.</p>
            {description_inner}
        </span>
        <div id="div_hint">Aucun indice</div>
        {gallery}
    </body></html>
    """


def test_scraper_normalizes_root_relative_description_image_urls():
    scraped = _scrape_html(_images_listing('<img src="/images/large/foo.jpg" />'))

    assert [img['url'] for img in scraped.images] == [
        'https://www.geocaching.com/images/large/foo.jpg'
    ]


def test_scraper_normalizes_protocol_relative_description_image_urls():
    scraped = _scrape_html(_images_listing('<img src="//img.geocaching.com/cache/abc.jpg" />'))

    assert [img['url'] for img in scraped.images] == [
        'https://img.geocaching.com/cache/abc.jpg'
    ]


def test_scraper_keeps_absolute_external_image_urls_unchanged():
    scraped = _scrape_html(_images_listing('<img src="https://cdn-example.com/pic.jpg" />'))

    assert [img['url'] for img in scraped.images] == ['https://cdn-example.com/pic.jpg']


def test_scraper_keeps_external_images_even_with_icons_in_their_path():
    """Le filtre « icons » ne vise que l'habillage UI de geocaching.com."""
    scraped = _scrape_html(_images_listing('<img src="https://cdn-example.com/icons/nature.png" />'))

    assert [img['url'] for img in scraped.images] == ['https://cdn-example.com/icons/nature.png']


def test_scraper_excludes_geocaching_ui_chrome_images_even_once_normalized():
    scraped = _scrape_html(_images_listing(
        '<img src="/images/wpttypes/8.png" />'
        '<img src="/images/icons/smilies/smile.gif" />'
        '<img src="/images/large/real.jpg" />'
    ))

    assert [img['url'] for img in scraped.images] == [
        'https://www.geocaching.com/images/large/real.jpg'
    ]


def test_scraper_deduplicates_the_same_image_twice_in_the_description():
    scraped = _scrape_html(_images_listing(
        '<img src="/images/large/dup.jpg" />'
        '<p>entre les deux</p>'
        '<img src="/images/large/dup.jpg" />'
    ))

    assert [img['url'] for img in scraped.images] == [
        'https://www.geocaching.com/images/large/dup.jpg'
    ]


def test_scraper_merges_a_description_image_also_present_in_the_gallery():
    """Une seule entrée, enrichie du type et du titre de la galerie, à la position d'origine."""
    scraped = _scrape_html(_images_listing(
        '<img src="https://img.geocaching.com/cache/first.jpg" />'
        '<img src="https://img.geocaching.com/cache/shared.jpg" />',
        '<a href="https://img.geocaching.com/cache/shared.jpg" data-title="La cascade">photo</a>',
    ))

    assert [img['url'] for img in scraped.images] == [
        'https://img.geocaching.com/cache/first.jpg',
        'https://img.geocaching.com/cache/shared.jpg',
    ]
    merged = scraped.images[1]
    assert merged['type'] == 'owner'
    assert merged['title'] == 'La cascade'


def test_scraper_a_poorer_later_occurrence_never_degrades_a_richer_entry():
    """L'occurrence de la description (type listing, sans titre) ne doit pas
    effacer la richesse de l'entrée de galerie, pas plus qu'une seconde
    occurrence de galerie plus pauvre."""
    scraped = _scrape_html(_images_listing(
        '<img src="https://img.geocaching.com/cache/shared.jpg" />',
        '<a href="https://img.geocaching.com/cache/shared.jpg" data-title="Spoiler: le coffre">photo</a>'
        '<a href="https://img.geocaching.com/cache/shared.jpg">photo bis</a>',
    ))

    assert len(scraped.images) == 1
    (entry,) = scraped.images
    assert entry['type'] == 'spoiler'
    assert entry['title'] == 'Spoiler: le coffre'


def test_scraper_normalizes_relative_gallery_hrefs():
    scraped = _scrape_html(_images_listing(
        '',
        '<a href="/cache/xyz.jpg" data-title="Vue">photo</a>',
    ))

    assert [img['url'] for img in scraped.images] == [
        'https://www.geocaching.com/cache/xyz.jpg'
    ]
    assert scraped.images[0]['type'] == 'owner'
    assert scraped.images[0]['title'] == 'Vue'


def test_scraper_images_simple_case_regression():
    """Comportement historique inchangé : image absolue de description en
    ``listing`` sans titre, entrée de galerie « spoiler » détectée au titre."""
    scraped = _scrape_html(_images_listing(
        '<img src="https://img.geocaching.com/cache/desc.jpg" />',
        '<a href="https://img.geocaching.com/cache/spoil.jpg" data-title="Spoiler: le trésor">photo</a>',
    ))

    assert scraped.images == [
        {'url': 'https://img.geocaching.com/cache/desc.jpg', 'type': 'listing'},
        {'url': 'https://img.geocaching.com/cache/spoil.jpg', 'title': 'Spoiler: le trésor', 'type': 'spoiler'},
    ]


def _hint_html(inner_html: str) -> str:
    """Listing minimal avec un ``div_hint`` au contenu fourni."""
    return f"""
    <html>
        <body>
            <h1>7-POLYGLOTTE</h1>
            <div id="div_hint">{inner_html}</div>
        </body>
    </html>
    """


def test_scraper_preserves_line_breaks_in_multiline_hints_with_br():
    scraped = _scrape_html(_hint_html('première ligne<br>deuxième ligne'))

    assert scraped.hints is not None
    first, rest = scraped.hints.split('\n', 1)
    assert first == 'première ligne'
    assert rest.lstrip('\n').startswith('deuxième ligne')


def test_scraper_preserves_line_breaks_in_multiline_hints_with_block_tags():
    scraped = _scrape_html(_hint_html('<p>première ligne</p><p>deuxième ligne</p>'))

    assert scraped.hints is not None
    assert '\n' in scraped.hints
    first, rest = scraped.hints.split('\n', 1)
    assert first == 'première ligne'
    assert rest.lstrip('\n').startswith('deuxième ligne')


def test_scraper_simple_hint_without_markup_stays_unchanged():
    scraped = _scrape_html(_hint_html('Sous un rocher'))

    assert scraped.hints == 'Sous un rocher'


def test_scraper_hints_none_when_div_hint_absent():
    scraped = _scrape_html('<html><body><h1>7-POLYGLOTTE</h1></body></html>')

    assert scraped.hints is None
