# Youtoube — historique des versions

## 1.0.0

Première version, en local (Docker, SQLite).

- Application web mobile installable sur l'écran d'accueil (manifest, mode plein écran sans barre d'adresse).
- Interface type appli vidéo : Accueil, Shorts, Abonnements, Vous, recherche, pages chaîne et playlist, mini-lecteur.
- Lecteur intégré : double tap ±10 s, appui long ×2, plein écran, choix qualité et vitesse, sous-titres,
  chapitres, reprise de lecture, lecture automatique, image dans l'image, contrôles écran verrouillé.
- Sans publicité : les flux vidéo sont lus directement (yt-dlp) sans le lecteur YouTube, et les segments
  sponsorisés sont sautés (SponsorBlock).
- Connexion Google (OAuth) mémorisée : abonnements, playlists, vidéos aimées, j'aime et abonnement.
  Sans compte configuré, abonnements et favoris sont enregistrés localement.

## 1.0.1

Nom affiché corrigé : « Youtoube ».

## 1.0.2

Icône de profil : photo du compte dans l'en-tête ; au toucher, photo, nom, adresse Gmail, accès à la chaîne et déconnexion.

## 1.0.3

- Une vidéo refusée affiche la raison sur le lecteur au lieu d'un écran noir.
- Cookies YouTube facultatifs (`data/youtube_cookies.txt`), utilisés seulement pour lire les vidéos.

## 1.0.4

- Onglet Shorts supprimé, ainsi que « Voir ma chaîne » dans le menu du profil.
- Accueil différent des abonnements : recommandations YouTube si des cookies de compte sont installés,
  sinon sélection aléatoire (tendances, chaînes regardées, thèmes).
- `scripts/get_cookies.py` : export des cookies YouTube de Firefox (local ou VPS).

## 1.0.5

Le lecteur s'adapte à la hauteur de l'écran : la barre du bas (dont le bouton plein écran) reste visible.
