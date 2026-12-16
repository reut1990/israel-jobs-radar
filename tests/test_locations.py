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
    for text in ["New York, NY", "Chicago, IL", "Remote", "London, United Kingdom", "Arad, Romania", "",
                 "Nazareth, PA", "Nazareth, Pennsylvania, United States", "Jerusalem, OH", "Bethlehem, PA"]:
        assert not is_israel(text), text


def test_multi_location_job_still_counts_israel():
    assert israeli_city("Nazareth, PA; Haifa") == "Haifa"
    assert israeli_city("New York, NY / Tel Aviv") == "Tel Aviv"
    assert israeli_city("Jerusalem, Israel") == "Jerusalem"
    assert israeli_city("Tel Aviv, IL") == "Tel Aviv"
    assert israeli_city("Nazareth Illit") == "Nazareth"
