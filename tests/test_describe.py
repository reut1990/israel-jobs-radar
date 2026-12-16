from jobradar.describe import describe, html_to_text, summarize
from jobradar.skills import find_skills

GREENHOUSE_STYLE = """&lt;p&gt;&lt;strong&gt;About Acme&lt;/strong&gt;&lt;/p&gt;
&lt;p&gt;Acme is a leading cybersecurity company founded in 2015 and backed by top VCs.&lt;/p&gt;
&lt;p&gt;&lt;strong&gt;About the role&lt;/strong&gt;&lt;/p&gt;
&lt;p&gt;We are looking for a Senior Backend Engineer to build the data pipelines behind our threat detection platform.
You will own services end to end.&lt;/p&gt;
&lt;p&gt;&lt;strong&gt;Requirements&lt;/strong&gt;&lt;/p&gt;
&lt;ul&gt;&lt;li&gt;5+ years with Python or Go&lt;/li&gt;&lt;li&gt;Experience with Kafka, PostgreSQL and AWS&lt;/li&gt;
&lt;li&gt;Hands-on Kubernetes and Docker&lt;/li&gt;&lt;li&gt;Excellent English&lt;/li&gt;&lt;/ul&gt;"""


def test_greenhouse_style_description():
    summary, skills = describe(GREENHOUSE_STYLE)
    assert summary.startswith("We are looking for a Senior Backend Engineer")
    assert skills[:6] == ["Python", "Go", "Kafka", "PostgreSQL", "AWS", "Kubernetes"]
    assert "Cybersecurity" not in skills          # from the company blurb, not the requirements
    assert skills[-1] == "English"                # spoken languages last


def test_summary_skips_company_blurb_without_headings():
    text = ("Acme is a global leader in payments, founded in 2010.\n"
            "As a Product Manager you will define the roadmap for our merchant onboarding experience.\n"
            "Benefits: lunch, gym.")
    assert summarize(text).startswith("As a Product Manager you will define")


def test_hebrew_description():
    text = ("תיאור המשרה\nלחברת הייטק מובילה בהרצליה דרוש/ה מפתח/ת Full Stack לעבודה על מערכות ענן.\n"
            "דרישות התפקיד\nניסיון של 3 שנים לפחות ב-React ו-Node.js\nניסיון עם AWS - יתרון\nאנגלית ברמה גבוהה")
    summary, skills = describe(text)
    assert summary.startswith("לחברת הייטק מובילה בהרצליה דרוש/ה מפתח/ת Full Stack")
    assert skills == ["React", "Node.js", "AWS", "English"]


def test_ordinary_words_are_not_skills():
    text = "We go fast. C level executives. Our R&D team will excel at it. Spring is nice. Rust never sleeps... rust."
    assert find_skills(text) == ["Rust"]
    assert find_skills("Strong programming skills in C, C++ or Go") == ["C", "C++", "Go"]


def test_long_sentence_is_cut_and_marked():
    long = "We are looking for " + "a very " * 38 + "good engineer."
    s = summarize(long)
    assert len(s) <= 221 and s.endswith("…")


def test_html_to_text_keeps_list_items_on_lines():
    assert html_to_text("<ul><li>Python</li><li>SQL</li></ul>") == "Python\nSQL"
