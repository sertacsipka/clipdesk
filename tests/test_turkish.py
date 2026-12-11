from clipdesk import turkish as tr


def test_upper_lower_turkish_i():
    assert tr.tr_upper("istanbul ılık") == "İSTANBUL ILIK"
    assert tr.tr_lower("IŞIK İzmir") == "ışık izmir"


def test_title_case_keeps_conjunctions_and_suffix():
    assert tr.title_case("istanbul ve izmir'de bir gün") == "İstanbul ve İzmir'de Bir Gün"


def test_sentence_case():
    assert tr.sentence_case("MERHABA DÜNYA. İYİ GÜNLER") == "Merhaba dünya. İyi günler"


def test_autocorrect_preserves_case():
    assert tr.autocorrect_word("herkez") == "herkes"
    assert tr.autocorrect_word("Herkez") == "Herkes"
    assert tr.autocorrect_word("YANLIZ") == "YALNIZ"
    assert tr.autocorrect_word("kitap") is None
    # gerçek kelimeler düzeltilmez
    for word in ("sitem", "eyer", "bayram", "orada"):
        assert tr.autocorrect_word(word) is None


def test_question_suffix():
    assert tr.question_split("geldimi") == "geldi mi"
    assert tr.question_split("gelecekmisin") == "gelecek misin"
    for word in ("bayramı", "sistemi", "tamamı", "kalemimi", "durumu", "ekonomi"):
        assert tr.question_split(word) is None, word


def test_check_and_fix():
    text = "herkez geldimi ? yanlız kaldım,ama"
    fixed = tr.fix_text(text)
    assert "herkes" in fixed and "yalnız" in fixed and "geldimi?" in fixed and "kaldım, ama" in fixed
    assert tr.fix_text(text, include_questions=True).count("geldi mi") == 1


def test_no_issue_for_decimal_and_clean_text():
    assert tr.check_text("Fiyat 3,5 TL oldu. Teşekkürler.") == []


def test_ascii_and_slug():
    assert tr.ascii_fold("Çağrı Işık Şölen") == "Cagri Isik Solen"
    assert tr.slugify("Örnek Derneği: Gönüllü Ol!") == "ornek-dernegi-gonullu-ol"
