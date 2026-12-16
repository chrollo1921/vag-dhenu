from vagdhenu_app import text_input as T

GITA = """श्रीभगवानुवाच
Chapter 4
यदा यदा हि धर्मस्य ग्लानिर्भवति भारत ।
अभ्युत्थानमधर्मस्य तदात्मानं सृजाम्यहम् ॥ ४-७ ॥

परित्राणाय साधूनां विनाशाय च दुष्कृताम् ।
धर्मसंस्थापनार्थाय सम्भवामि युगे युगे ॥ ४.८ ॥
12
"""


def test_split_on_double_danda_and_drop_numbers():
    vs = T.split_verses(GITA)
    assert len(vs) == 2
    assert "४" not in vs[0].text and "Chapter" not in vs[0].text
    assert vs[1].text.splitlines() == ["परित्राणाय साधूनां विनाशाय च दुष्कृताम् ।",
                                      "धर्मसंस्थापनार्थाय सम्भवामि युगे युगे ॥"]


def test_ascii_pipes_and_double_danda_variants():
    vs = T.split_verses("वक्रतुण्ड महाकाय सूर्यकोटिसमप्रभ | निर्विघ्नं कुरु मे देव सर्वकार्येषु सर्वदा || 1 ||")
    assert len(vs) == 1
    assert vs[0].text == "वक्रतुण्ड महाकाय सूर्यकोटिसमप्रभ ।\nनिर्विघ्नं कुरु मे देव सर्वकार्येषु सर्वदा ॥"


def test_blank_lines_when_no_double_danda():
    vs = T.split_verses("गुरुर्ब्रह्मा गुरुर्विष्णुः\nगुरुर्देवो महेश्वरः\n\nगुरुः साक्षात् परं ब्रह्म\nतस्मै श्रीगुरवे नमः")
    assert len(vs) == 2
    assert vs[0].text.count("\n") == 1


def test_line_and_whole_modes():
    text = "राम राम\nकृष्ण कृष्ण\nशिव शिव"
    assert len(T.split_verses(text, T.SPLIT_LINES)) == 3
    assert len(T.split_verses(text, T.SPLIT_WHOLE)) == 1


def test_other_scripts_kept():
    vs = T.split_verses("ಗುರುರ್ಬ್ರಹ್ಮಾ ಗುರುರ್ವಿಷ್ಣುಃ । ಗುರುರ್ದೇವೋ ಮಹೇಶ್ವರಃ ॥")
    assert len(vs) == 1 and "ಗುರುರ್ಬ್ರಹ್ಮಾ" in vs[0].text


def test_no_indic_text():
    assert T.split_verses("Just English here.\nPage 3") == []


def test_i_matra_repair():
    assert T.fix_i_matra_order("िस्थतः िकम्") == "स्थितः किम्"
    assert T.fix_i_matra_order("स्थितः किम्") == "स्थितः किम्"


def test_aksharas_and_ratio():
    assert T.count_aksharas("यदा यदा हि धर्मस्य ग्लानिर्भवति भारत") == 16
    assert T.indic_ratio("abc") == 0.0
    assert T.indic_ratio("राम") == 1.0


def test_read_text_bytes_bom_and_utf16():
    assert T.read_text_bytes("﻿राम".encode("utf-8")) == "राम"
    assert T.read_text_bytes("राम".encode("utf-16")) == "राम"


def test_pdf_extraction():
    import os

    data = open(os.path.join(os.path.dirname(__file__), "data", "gita_sample.pdf"), "rb").read()
    assert T.pdf_page_count(data) == 1
    vs = T.split_verses(T.fix_i_matra_order(T.read_pdf_bytes(data)))
    assert [v.text for v in vs] == [
        "यदा यदा हि धर्मस्य ग्लानिर्भवति भारत ।\nअभ्युत्थानमधर्मस्य तदात्मानं सृजाम्यहम् ॥",
        "परित्राणाय साधूनां विनाशाय च दुष्कृताम् ।\nधर्मसंस्थापनार्थाय सम्भवामि युगे युगे ॥",
    ]
