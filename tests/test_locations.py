from jobradar.locations import israeli_city, is_israel


def test_city_spellings_map_to_one_name():
    for text in ["Tel Aviv-Yafo, Israel", "TLV", "תל אביב-יפו", "Tel-Aviv", "Tel Aviv, Tel Aviv District, Israel"]:
        assert israeli_city(text) == "Tel Aviv", text
    assert israeli_city("Petach Tikva") == "Petah Tikva"
    assert israeli_city("יקנעם עילית, ישראל") == "Yokneam"
    assert israeli_city("Herzliya Pituach") == "Herzliya"


def test_country_only():
    assert israeli_city("Remote, Israel") == "Israel"
    assert israeli_city("ישראל") == "Israel"


def test_not_israel():
    for text in ["New York, NY", "Chicago, IL", "Remote", "London, United Kingdom", "Arad, Romania", ""]:
        assert not is_israel(text), text
