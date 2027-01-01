# OptiPlein Marketing V1.0 — guide de validation

Service Python indépendant du site. Il utilise le logo de `static/logo.png` et le [flux instantané officiel](https://donnees.roulez-eco.fr/opendata/instantane) de `update_data.py`. Aucun changement dans FastAPI, ses comptes, ses tables ou son déploiement. Seul le fichier de planification se trouve hors de marketing/.

**État initial** — simulation, arrêt d’urgence enclenché, aucun réseau sélectionné, verrou serveur fermé et workflow inactif. Aucune API d’IA. Les captures dans [examples](examples) sont des archives datées, à ne pas diffuser comme prix actuels.

## Installer sans modifier le site

Prévoir une machine Linux existante avec stockage persistant. GitHub Actions déclenche les contrôles, le serveur conserve les consentements, le journal et les médias. Ne souscrire aucun hébergement. Vérifier les quotas de minutes avant d’activer un dépôt privé, à raison de 96 déclenchements possibles par jour. Pour éviter tout dépassement, laisser le workflow éteint en l’absence de minutes gratuites suffisantes.

Depuis la racine du dépôt, sur Debian ou Ubuntu avec Python 3.11 ou 3.12 et les droits d’installation nécessaires, exécuter

```sh
sudo apt-get install python3-venv ffmpeg fonts-dejavu-core tzdata
# Facultatif pour la narration française
sudo apt-get install espeak
cd marketing
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
export MARKETING_ADMIN="$(openssl rand -hex 32)"
export MARKETING_CRON="$(openssl rand -hex 32)"
gunicorn -w 1 --threads 5 -t 840 -b 127.0.0.1:8081 app:app
```

En exploitation, créer deux valeurs distinctes et durables dans le gestionnaire de secrets de l’hébergeur au lieu de les régénérer. Conserver le mot de passe admin dans un coffre. Ne jamais le placer dans une URL. Ouvrir le service local sur le port 8081 avec l’utilisateur **admin** et le mot de passe MARKETING_ADMIN. Un seul processus et plusieurs threads permettent un arrêt en cours de préparation. Installer derrière un proxy HTTPS sur un sous-domaine dédié, sans cache ni journal des en-têtes ou corps, avec limitation des essais, accès privé ou filtrage IP à l’administration et aux médias. Autoriser POST /tick depuis GitHub avec son seul jeton. Garder le port interne privé, le débogage éteint et les dépendances à jour. Pour fermer la session Basic sur mobile, fermer la session de navigation privée.

Définir MARKETING_DATA vers un dossier persistant privé en dehors du site, accessible en écriture au seul compte du service. Par défaut, le dossier local state est ignoré par Git. Sauvegarder la base SQLite et les fichiers ensemble. Surveiller l’espace, archiver les anciens répertoires de médias hors galerie et conserver le journal. Ne jamais réinitialiser la base pour relancer un envoi.

## Vérifier avant toute activation

1. Choisir les villes, les départements (préfixe postal, 20 pour la Corse), les carburants, les modèles et les appels à l’action. Enregistrer puis générer et actualiser la galerie après rendu. Les aperçus libres ne peuvent pas partir.
2. En simulation, cocher les réseaux à éprouver, enregistrer puis reprendre. Pour tester localement un contrôle sans attendre Actions, appeler depuis le serveur
   ```sh
   curl -f -X POST -H "Authorization: Bearer $MARKETING_CRON" http://127.0.0.1:8081/tick
   ```
3. Après revue et fusion ultérieure autorisée uniquement, enregistrer dans GitHub → Settings → Secrets and variables → Actions les secrets MARKETING_URL (origine HTTPS sans barre finale) et MARKETING_CRON (même secret que le serveur). La variable de dépôt MARKETING_ENABLED doit valoir true pour permettre les contrôles. Les tâches planifiées dépendent de la branche par défaut et peuvent être retardées ou omises. Le workflow ne lit aucun jeton social.
4. Vérifier les entrées « simulation » dans l’historique. Paris gère les changements d’heure. Les créneaux restent ouverts 45 minutes. À 06 h 30 le service collecte et prépare, à 07 h il propose le bon plan (week-end le vendredi), à midi le duel et à 18 h une vidéo (bilan le dimanche). Un sujet déjà préparé depuis trois jours est écarté. Une absence de données peut laisser un créneau vide.
5. Le mode manuel requiert le bouton de validation du contenu programmé avant son créneau. Changer les réglages invalide le lot précédent. L’automatique exige les mêmes contrôles de données. Le serveur bloque tout envoi tant que MARKETING_LIVE ne vaut pas TECHNIQUE_VALIDEE. **Ne pas définir cette valeur avant recette technique et autorisation explicite.** Commencer ensuite sur des comptes de test autorisés, en manuel. Vérifier la destination, le texte, les droits et la visibilité.
6. Arrêt d’urgence bloque les prochains envois. Il ne peut rappeler une requête déjà transmise. Pour couper durablement, retirer le verrou d’activation côté hébergeur, désactiver le workflow et révoquer les jetons si nécessaire.

## Connexions officielles

Réserver les variables sociales au coffre de l’hébergeur. Configurer les URL de redirection HTTPS exactes, la politique de confidentialité et la suppression des données chez chaque fournisseur. Utiliser leurs procédures OAuth avec un état aléatoire vérifié et PKCE si requis. Échanger le code côté serveur via un client OAuth autorisé. L’interface ne collecte aucun mot de passe social et ne fournit pas de callback OAuth. Restreindre les droits aux comptes administrés. Réexaminer les versions, autorisations, quotas et conditions au moment de la recette.

### Facebook Pages

1. Créer une application sur [Meta for Developers](https://developers.facebook.com/docs/pages-api/), associer l’entreprise et ajouter Facebook Login pour l’entreprise selon le parcours disponible.
2. Connecter un administrateur ayant le droit de créer du contenu sur la Page. Demander pages_show_list, pages_read_engagement et pages_manage_posts. Obtenir l’accès avancé, la vérification d’entreprise et l’examen App Review lorsque requis.
3. Échanger le jeton utilisateur contre un jeton longue durée selon la [procédure Meta](https://developers.facebook.com/docs/facebook-login/guides/access-tokens/). Avec Graph API Explorer de votre application, lire /me/accounts avec les champs id,name,access_token,tasks. Vérifier la Page et les tâches. Placer son identifiant dans FB_PAGE et son jeton de Page dans FACEBOOK_TOKEN.
4. Contrôler la validité avec Access Token Debugger. Refaire l’autorisation et remplacer le secret en cas de révocation ou d’expiration. Le connecteur Graph v25.0 envoie une photo verticale ou une vidéo. Tester la lecture des réactions et commentaires selon les droits de l’objet renvoyé.

### Instagram professionnel

1. Passer en compte professionnel et le relier à la Page. Choisir [Instagram API avec Facebook Login](https://developers.facebook.com/docs/instagram-platform/instagram-api-with-facebook-login/) dans l’application Meta.
2. Ajouter instagram_basic et instagram_content_publish avec les autorisations de lecture de Page. Demander les accès avancés nécessaires. Vérifier les éventuelles exigences de publication de Page et d’authentification à deux facteurs.
3. Lire /{page-id}?fields=instagram_business_account et vérifier le compte. Stocker son id dans IG_ACCOUNT et le jeton autorisé pour ce compte dans INSTAGRAM_TOKEN. Renouveler par le même parcours Meta.
4. Contrôler /{ig-id}/content_publishing_limit avant campagne. Le service transfère le MP4 par chargement reprenable, attend FINISHED puis demande media_publish. Vérifier le Reel et les compteurs de mentions J’aime et commentaires. En cas d’attente excessive, examiner le compte avant toute intervention.

### TikTok

1. Inscrire l’application sur [TikTok for Developers](https://developers.tiktok.com/doc/content-posting-api-get-started/), activer Login Kit et Content Posting API, choisir Upload et faire approuver video.upload. Vérifier que le cas d’usage est admis. Une application interne de gestion de comptes peut être refusée.
2. Faire autoriser le compte créateur et échanger le code sur /v2/oauth/token/. Stocker l’access_token dans TIKTOK_TOKEN. Conserver le refresh_token dans le coffre du client OAuth. Avant expiration, demander grant_type=refresh_token sur le même endpoint, remplacer les deux secrets en cas de rotation et redémarrer le service.
3. Obtenir la validation individuelle dans la galerie. Le MP4 est envoyé à la boîte de réception, même en mode automatique. Le créateur ouvre la notification, vérifie le média, ajoute la description et les mentions commerciales requises, choisit confidentialité et interactions puis publie lui-même. L’historique expose le statut de transfert. Aucun Direct Post ni consentement implicite.

### YouTube Shorts

1. Dans Google Cloud Console, créer ou choisir un projet gratuit et activer [YouTube Data API v3](https://developers.google.com/youtube/v3/guides/uploading_a_video). Configurer l’écran de consentement et les comptes de test, puis un client OAuth Web avec sa redirection autorisée.
2. Autoriser la chaîne voulue avec youtube.upload et youtube.readonly, access_type=offline et consentement explicite. Échanger le code et placer YT_CLIENT_ID, YT_CLIENT_SECRET et YT_REFRESH_TOKEN dans le coffre. Le service obtient un jeton court à chaque opération. En cas de invalid_grant, réautoriser la chaîne.
3. Définir YT_PRIVACY sur private pour la recette. Vérifier la déclaration de public, ici contenu automobile non destiné aux enfants, et les obligations commerciales. Les projets non audités peuvent être limités aux vidéos privées. Obtenir la vérification OAuth et l’audit de conformité si nécessaires avant diffusion publique.
4. Vérifier le quota videos.insert, la chaîne, le traitement et les statistiques dans Studio. Le format vertical de 18 s est éligible aux Shorts, la classification reste celle de YouTube.

## Contrôles et limites

- La base contient des millièmes d’euro. Prix âgés de 24 h maximum, au moins une observation de moins de six heures dans le flux, coordonnées métropolitaines, identifiants uniques, carburant sans rupture déclarée, prix de 0,40 à 3,50 € et à ±20 % de la médiane sur au moins 100 observations. Absence de rupture ne garantit pas le stock. Les horaires d’ouverture ne sont pas garantis.
- Classements limités aux prix retenus. Écart brut multiplié par 30, 50 ou 70 litres entre stations distantes de 5 km maximum à vol d’oiseau. Aucune promesse de gain après déplacement. Pour un trajet, saisir une ligne par paire de stations au format indiqué dans l’aide. Relever les identifiants dans stations.csv et mesurer les kilomètres routiers supplémentaires sur OptiPlein à péages constants. Le calcul déduit kilomètres × consommation / 100 × prix de référence. Le trajet et le détour doivent être vérifiés manuellement.
- Moyennes nationales simples sur au moins 500 observations et 70 préfixes postaux pour le relevé courant. Les évolutions comparent les mêmes stations aux relevés matinaux de J−1 ou J−7. Aucun bilan inventé pendant le démarrage. Toute preuve périmée ou modifiée bloque le contenu contrôlé.
- Réservation transactionnelle avant écriture distante, une tentative par réseau et créneau, trois maximum par jour, simulations comprises. Les lectures GET réessaient certaines erreurs 429 et 5xx. Une écriture incertaine reste « à vérifier ». Examiner les outils officiels, les quotas, les autorisations et le contenu du compte. Aucun renvoi aveugle. Les métriques sont relevées sur demande, selon les permissions.
- Pour refaire les exemples du jour, télécharger le ZIP officiel puis exécuter `python examples.py /chemin/instantane.zip` dans marketing. Les exemples versionnés ont été générés le 18 décembre 2026. Aucune donnée de test synthétique n’alimente le planificateur.
