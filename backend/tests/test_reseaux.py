"""Meta et LinkedIn : connexion, publication, campagnes, statistiques et boîte de réception (API simulées).

Lancement : python -m pytest tests
"""
import asyncio
import json

import httpx
import pytest

from app import reseaux
from app.config import settings
from app.generation import proposer_reponse
from app.reseaux import ErreurReseau

PLAN = {"nom": "Lancement", "budget_quotidien_eur": 25.5, "url_finale": "https://dupont.fr",
        "titres": ["Pain frais", "Essai"], "descriptions": ["Le meilleur pain du quartier.", "Venez goûter."]}


@pytest.fixture
def api(monkeypatch):
    """Remplace Meta et LinkedIn : `reponses` associe (méthode, fin de chemin) à une réponse ; les appels sont gardés."""
    appels, reponses = [], {}

    def repondre(requete: httpx.Request):
        corps = json.loads(requete.content) if requete.content and requete.headers.get("content-type", "").startswith("application/json") else {}
        appels.append({"methode": requete.method, "url": str(requete.url), "chemin": requete.url.path,
                       "params": dict(requete.url.params), "corps": corps, "entetes": dict(requete.headers)})
        for (methode, fin), reponse in reponses.items():
            if requete.method == methode and requete.url.path.endswith(fin):
                return reponse(requete) if callable(reponse) else reponse
        return httpx.Response(404, json={"error": {"message": f"inattendu : {requete.url.path}"}})

    original = httpx.AsyncClient
    monkeypatch.setattr(reseaux.httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(repondre), **kw))
    monkeypatch.setattr(reseaux, "PAUSE_INSTAGRAM", 0)
    r = settings()
    r.meta_app_id, r.meta_app_secret = "app", "secret"
    r.linkedin_client_id, r.linkedin_client_secret = "li", "li-secret"
    return appels, reponses


def run(coroutine):
    return asyncio.run(coroutine)


def test_meta_connexion_jeton_longue_duree(api):
    appels, reponses = api
    reponses[("GET", "/oauth/access_token")] = lambda r: httpx.Response(200, json=(
        {"access_token": "long", "expires_in": 5184000} if r.url.params.get("grant_type") == "fb_exchange_token"
        else {"access_token": "court"}))
    reponses[("GET", "/me")] = httpx.Response(200, json={"name": "Marie Dupont"})
    resultat = run(reseaux.meta_echanger_code("code"))
    assert resultat == {"jeton": "long", "expire_dans": 5184000, "compte": "Marie Dupont"}
    assert appels[1]["params"]["fb_exchange_token"] == "court"
    assert "instagram_content_publish" in reseaux.meta_url_autorisation("etat")


def test_publication_facebook_et_instagram(api):
    appels, reponses = api
    reponses[("POST", "/123/feed")] = httpx.Response(200, json={"id": "123_456"})
    reponses[("POST", "/ig1/media")] = httpx.Response(200, json={"id": "conteneur"})
    etats = iter(["IN_PROGRESS", "FINISHED"])
    reponses[("GET", "/conteneur")] = lambda r: httpx.Response(200, json={"status_code": next(etats)})
    reponses[("POST", "/ig1/media_publish")] = httpx.Response(200, json={"id": "media9"})
    reponses[("GET", "/media9")] = httpx.Response(200, json={"permalink": "https://instagram.com/p/abc"})

    assert run(reseaux.facebook_publier("123", "jp", "Bonjour", None)) == {"id": "123_456", "lien": "https://www.facebook.com/123_456"}
    assert run(reseaux.instagram_publier("ig1", "jp", "Bonjour", "https://img.fr/a.jpg"))["lien"] == "https://instagram.com/p/abc"
    conteneur = next(a for a in appels if a["chemin"].endswith("/ig1/media"))
    assert conteneur["corps"] == {"image_url": "https://img.fr/a.jpg", "caption": "Bonjour"}
    with pytest.raises(ErreurReseau, match="image est obligatoire"):
        run(reseaux.instagram_publier("ig1", "jp", "Bonjour", None))


def test_campagne_meta_en_pause_avec_declaration_europeenne(api):
    appels, reponses = api
    for fin, identifiant in [("/campaigns", "c1"), ("/adsets", "s1"), ("/adcreatives", "cr1"), ("/ads", "a1")]:
        reponses[("POST", f"act_9{fin}")] = httpx.Response(200, json={"id": identifiant})
    assert run(reseaux.meta_creer_campagne({"ad_account": "act_9", "page_id": "123"}, "jeton", PLAN, "Dupont")) == "c1"
    campagne, ensemble, creation, pub = (a["corps"] for a in appels)
    assert campagne["status"] == "PAUSED" and campagne["objective"] == "OUTCOME_TRAFFIC"
    assert ensemble["status"] == "PAUSED" and ensemble["daily_budget"] == 2550
    assert ensemble["dsa_beneficiary"] == ensemble["dsa_payor"] == "Dupont"
    assert ensemble["targeting"]["geo_locations"] == {"countries": ["FR"]}
    assert creation["object_story_spec"]["link_data"]["link"] == "https://dupont.fr"
    assert pub == {"name": pub["name"], "adset_id": "s1", "creative": {"creative_id": "cr1"}, "status": "PAUSED"}


def test_boite_meta_regroupe_commentaires_et_messages(api):
    _, reponses = api
    reponses[("GET", "/123/feed")] = httpx.Response(200, json={"data": [{"message": "Nouveau pain", "permalink_url": "https://fb/1",
        "comments": {"data": [{"id": "cm1", "from": {"name": "Sophie"}, "message": "Ouvert dimanche ?", "created_time": "2026-11-05T10:00:00+0000"}]}}]})
    reponses[("GET", "/123/conversations")] = lambda r: httpx.Response(200, json={"data": [
        {"messages": {"data": [{"message": "Commande pour 30 ?", "from": {"id": "psid7", "name": "Julien"}, "created_time": "2026-11-05T11:00:00+0000"}]}},
        {"messages": {"data": [{"message": "Merci !", "from": {"id": "123", "name": "Boulangerie"}}]}},
    ]} if r.url.params["platform"] == "messenger" else {"data": []})
    elements = run(reseaux.meta_boite({"page_id": "123", "page_jeton": "jp"}))
    assert [(e["type"], e["auteur"], e["id"]) for e in elements] == [("commentaire", "Sophie", "cm1"), ("message", "Julien", "psid7")]


def test_reponse_meta_selon_le_type(api):
    appels, reponses = api
    reponses[("POST", "/123/messages")] = httpx.Response(200, json={})
    reponses[("POST", "/cm1/replies")] = httpx.Response(200, json={})
    run(reseaux.meta_repondre({"page_id": "123", "page_jeton": "jp"}, "facebook", "message", "psid7", "Oui !"))
    run(reseaux.meta_repondre({"page_id": "123", "page_jeton": "jp"}, "instagram", "commentaire", "cm1", "Merci"))
    assert appels[0]["corps"] == {"recipient": {"id": "psid7"}, "messaging_type": "RESPONSE", "message": {"text": "Oui !"}}
    assert appels[1]["corps"] == {"message": "Merci"}


def test_publication_et_campagne_linkedin(api):
    appels, reponses = api
    reponses[("POST", "/rest/posts")] = httpx.Response(201, headers={"x-restli-id": "urn:li:share:77"})
    reponses[("GET", "/rest/adAccounts/555")] = httpx.Response(200, json={"currency": "EUR"})
    reponses[("POST", "/adCampaignGroups")] = httpx.Response(201, headers={"x-restli-id": "88"})
    reponses[("POST", "/adCampaigns")] = httpx.Response(201, headers={"x-restli-id": "99"})

    publie = run(reseaux.linkedin_publier("urn:li:organization:1", "jeton", "Bonjour LinkedIn"))
    assert publie["lien"] == "https://www.linkedin.com/feed/update/urn:li:share:77"
    assert appels[0]["entetes"]["linkedin-version"] == settings().linkedin_api_version
    assert appels[0]["corps"]["author"] == "urn:li:organization:1" and appels[0]["corps"]["lifecycleState"] == "PUBLISHED"

    urn = run(reseaux.linkedin_creer_campagne({"ad_account": "urn:li:sponsoredAccount:555"}, "jeton", PLAN))
    assert urn == "urn:li:sponsoredCampaign:99"
    groupe, campagne = appels[2]["corps"], appels[3]["corps"]
    assert groupe["status"] == campagne["status"] == "DRAFT"
    assert campagne["campaignGroup"] == "urn:li:sponsoredCampaignGroup:88"
    assert campagne["dailyBudget"] == {"amount": "25.50", "currencyCode": "EUR"}


def test_erreur_meta_lisible(api):
    _, reponses = api
    reponses[("POST", "/123/feed")] = httpx.Response(400, json={"error": {"message": "(#200) Permissions error",
                                                                        "error_user_msg": "Vous n'avez pas le droit de publier sur cette Page."}})
    with pytest.raises(ErreurReseau, match="Vous n'avez pas le droit de publier"):
        run(reseaux.facebook_publier("123", "jp", "Bonjour", None))


def test_reponse_proposee_en_demo():
    texte = run(proposer_reponse("Vous êtes ouverts dimanche ?", "facebook", "Marque : Boulangerie Dupont"))
    assert "Boulangerie Dupont" in texte and "privé" in texte


def test_connexion_expiree_message_simple(api):
    _, reponses = api
    reponses[("POST", "/123/feed")] = httpx.Response(400, json={"error": {"message": "Invalid OAuth access token", "code": 190}})
    with pytest.raises(ErreurReseau, match="La connexion Meta n'est plus valable"):
        run(reseaux.facebook_publier("123", "jp", "Bonjour", None))


def test_tiktok_brouillon_photo(api, monkeypatch):
    appels, reponses = api
    monkeypatch.setattr(reseaux, "PAUSE_TIKTOK", 0)
    reponses[("POST", "/post/publish/content/init/")] = httpx.Response(200, json={"data": {"publish_id": "p1"}, "error": {"code": "ok"}})
    etats = iter(["PROCESSING_DOWNLOAD", "SEND_TO_USER_INBOX"])
    reponses[("POST", "/post/publish/status/fetch/")] = lambda r: httpx.Response(200, json={"data": {"status": next(etats)}, "error": {"code": "ok"}})
    resultat = run(reseaux.tiktok_publier("jeton", "Notre baguette 🥖 #pain", "https://img.fr/a.jpg", direct=False))
    assert resultat == {"id": "p1", "lien": "", "brouillon": True}
    corps = appels[0]["corps"]
    assert corps["post_mode"] == "MEDIA_UPLOAD" and corps["media_type"] == "PHOTO"
    assert corps["source_info"]["photo_images"] == ["https://img.fr/a.jpg"] and "privacy_level" not in corps["post_info"]


def test_tiktok_video_directe_avec_confidentialite_autorisee(api, monkeypatch):
    appels, reponses = api
    monkeypatch.setattr(reseaux, "PAUSE_TIKTOK", 0)
    reponses[("POST", "/post/publish/creator_info/query/")] = httpx.Response(200, json={
        "data": {"privacy_level_options": ["SELF_ONLY"]}, "error": {"code": "ok"}})
    reponses[("POST", "/post/publish/video/init/")] = httpx.Response(200, json={"data": {"publish_id": "p2"}, "error": {"code": "ok"}})
    reponses[("POST", "/post/publish/status/fetch/")] = httpx.Response(200, json={
        "data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [7311]}, "error": {"code": "ok"}})
    resultat = run(reseaux.tiktok_publier("jeton", "Vidéo", "https://cdn.fr/v.mp4", direct=True))
    assert resultat["lien"] == "https://www.tiktok.com/video/7311" and not resultat["brouillon"]
    assert appels[1]["corps"]["post_info"]["privacy_level"] == "SELF_ONLY"
    assert appels[1]["corps"]["source_info"] == {"source": "PULL_FROM_URL", "video_url": "https://cdn.fr/v.mp4"}


def test_tiktok_erreurs(api, monkeypatch):
    _, reponses = api
    monkeypatch.setattr(reseaux, "PAUSE_TIKTOK", 0)
    with pytest.raises(ErreurReseau, match="obligatoire"):
        run(reseaux.tiktok_publier("jeton", "Texte seul", None, direct=False))
    reponses[("POST", "/post/publish/content/init/")] = httpx.Response(200, json={"error": {"code": "access_token_invalid", "message": "x"}})
    with pytest.raises(ErreurReseau, match="La connexion TikTok n'est plus valable"):
        run(reseaux.tiktok_publier("jeton", "Photo", "https://img.fr/a.jpg", direct=False))
    reponses[("POST", "/post/publish/content/init/")] = httpx.Response(200, json={"data": {"publish_id": "p3"}, "error": {"code": "ok"}})
    reponses[("POST", "/post/publish/status/fetch/")] = httpx.Response(200, json={"data": {"status": "FAILED", "fail_reason": "url_ownership_unverified"}, "error": {"code": "ok"}})
    with pytest.raises(ErreurReseau, match="domaine est validé"):
        run(reseaux.tiktok_publier("jeton", "Photo", "https://img.fr/a.jpg", direct=False))


def test_tiktok_connexion_et_renouvellement(api):
    appels, reponses = api
    settings().tiktok_client_key, settings().tiktok_client_secret = "cle", "secret"
    reponses[("POST", "/oauth/token/")] = lambda r: httpx.Response(200, json={
        "access_token": "acces2" if b"refresh_token" in r.content else "acces1",
        "expires_in": 86400, "refresh_token": "rafraichi", "refresh_expires_in": 31536000})
    reponses[("GET", "/user/info/")] = httpx.Response(200, json={"data": {"user": {"display_name": "Boulangerie Dupont"}}, "error": {"code": "ok"}})
    connecte = run(reseaux.tiktok_echanger_code("code"))
    assert (connecte["jeton"], connecte["compte"], connecte["rafraichissement"]) == ("acces1", "Boulangerie Dupont", "rafraichi")
    assert run(reseaux.tiktok_rafraichir("rafraichi"))["jeton"] == "acces2"
    assert "video.publish" in reseaux.tiktok_url_autorisation("etat")


def test_page_facebook_lecture_et_modification(api):
    appels, reponses = api
    reponses[("GET", "/p1")] = httpx.Response(200, json={
        "name": "Boulangerie Dupont", "about": "Pain au levain", "phone": "01 02 03 04 05",
        "emails": ["contact@dupont.fr"], "hours": {"mon_1_open": "08:00", "mon_1_close": "19:00"},
        "cover": {"source": "https://img/couv.jpg"}})
    reponses[("POST", "/p1")] = httpx.Response(200, json={"success": True})
    reponses[("POST", "/p1/photos")] = httpx.Response(200, json={"id": "photo9"})
    page = run(reseaux.facebook_lire_page("p1", "jeton-page"))
    assert page["a_propos"] == "Pain au levain" and page["email"] == "contact@dupont.fr"
    assert page["couverture"] == "https://img/couv.jpg" and page["description"] == ""

    run(reseaux.facebook_modifier_page("p1", "jeton-page", {
        "a_propos": " Nouveau texte ", "telephone": None, "email": "", "horaires": {"tue_1_open": "09:00", "tue_1_close": "18:30"},
        "couverture_url": "https://img/nouvelle.jpg"}))
    modifs = [a for a in appels if a["methode"] == "POST"]
    # Seuls les champs fournis partent ; un e-mail vide efface l'adresse.
    assert modifs[0]["corps"] == {"about": "Nouveau texte", "emails": [], "hours": {"tue_1_open": "09:00", "tue_1_close": "18:30"}}
    assert modifs[1]["corps"] == {"url": "https://img/nouvelle.jpg", "published": False}
    assert modifs[2]["corps"] == {"cover": "photo9"}
    assert all(a["params"]["access_token"] == "jeton-page" for a in modifs)
    assert "pages_manage_metadata" in reseaux.meta_url_autorisation("etat")


def test_horaires_page_verifies():
    with pytest.raises(ErreurReseau, match="09:00"):
        reseaux.horaires_valides({"mon_1_open": "9h", "mon_1_close": "18:00"})
    with pytest.raises(ErreurReseau, match="ouverture et de fermeture"):
        reseaux.horaires_valides({"mon_1_open": "09:00"})
    with pytest.raises(ErreurReseau, match="inconnu"):
        reseaux.horaires_valides({"lundi_open": "09:00"})


def test_depense_meta_par_mois_et_lien_de_paiement(api):
    appels, reponses = api
    reponses[("GET", "/c1/insights")] = httpx.Response(200, json={"data": [
        {"spend": "12.50", "date_start": "2026-11-20"}, {"spend": "3", "date_start": "2026-12-01"}]})
    assert run(reseaux.meta_depenses_par_mois("j", "c1")) == {"2026-11": 12.5, "2026-12": 3.0}
    assert appels[0]["params"]["time_increment"] == "monthly"
    assert reseaux.lien_paiement("meta", {"ad_account": "act_42"}).endswith("asset_id=42")
    assert "ads.google.com" in reseaux.lien_paiement("google", {})


def test_campagne_meta_avec_photo_et_date_de_fin(api):
    import base64
    from datetime import datetime, timezone

    appels, reponses = api
    for fin, identifiant in [("/campaigns", "c1"), ("/adsets", "s1"), ("/adcreatives", "cr1"), ("/ads", "a1")]:
        reponses[("POST", f"act_9{fin}")] = httpx.Response(200, json={"id": identifiant})
    reponses[("POST", "act_9/adimages")] = httpx.Response(200, json={"images": {"bytes": {"hash": "h42"}}})
    fin = datetime(2026, 12, 3, tzinfo=timezone.utc)
    run(reseaux.meta_creer_campagne({"ad_account": "act_9", "page_id": "123"}, "j", PLAN, "Dupont", fin=fin,
                                    image=b"photo"))
    corps = {a["chemin"].rsplit("/", 1)[-1]: a["corps"] for a in appels}
    assert base64.b64decode(corps["adimages"]["bytes"]) == b"photo"
    assert corps["adcreatives"]["object_story_spec"]["link_data"]["image_hash"] == "h42"
    assert corps["adsets"]["end_time"] == fin.isoformat()
