# Globe géopolitique

Un globe interactif des événements géopolitiques majeurs. Les propositions viennent de GDELT, et rien n'est publié sans validation dans la console.

Tout est gratuit et rien ne tourne sur votre ordinateur :

| Rôle | Service | Fichiers |
|---|---|---|
| Site public (globe) et console | GitHub Pages | `docs/` |
| Base de données et connexion | Supabase | `supabase/schema.sql` |
| Collecte GDELT toutes les 15 min | GitHub Actions | `collector/`, `.github/workflows/collect.yml` |

---

## Mise en ligne, pas à pas (environ 30 minutes)

Les noms des boutons peuvent varier légèrement selon les mises à jour de GitHub et de Supabase.

### 1. Mettre le code sur GitHub

1. Créez un compte sur **github.com** si besoin.
2. En haut à droite : **+** → **New repository**.
   - Nom : `globe-geopolitique`
   - Visibilité : **Public** (obligatoire pour que la collecte automatique soit gratuite ; aucun secret n'est dans le code).
   - Cliquez sur **Create repository**.
3. Sur la page du dépôt vide, cliquez sur **uploading an existing file**.
4. Ouvrez le dossier décompressé `globe-web` sur votre ordinateur et **glissez tout son contenu** dans la page : les dossiers `.github`, `collector`, `docs`, `supabase` et le fichier `README.md`.
   Vérifiez que le dossier `.github` est bien dans la liste : sans lui, pas de collecte automatique.
   S'il manque (certains navigateurs ignorent les dossiers commençant par un point) : après l'envoi, **Add file** → **Create new file**, tapez comme nom `.github/workflows/collect.yml`, collez le contenu de ce fichier, puis **Commit changes**.
5. Cliquez sur **Commit changes**.

### 2. Créer la base de données Supabase

1. Créez un compte sur **supabase.com** (vous pouvez vous connecter avec GitHub).
2. **New project** :
   - Nom : `globe-geopolitique`
   - Mot de passe de la base : générez-en un et gardez-le de côté (vous n'en aurez normalement pas besoin).
   - Région : **Paris** (ou Francfort).
   - Attendez une à deux minutes que le projet soit prêt.
3. **Créer les tables** : menu de gauche → **SQL Editor** → nouvelle requête.
   - Ouvrez `supabase/schema.sql`, copiez **tout** le contenu et collez-le.
   - **Tout en bas**, remplacez `VOTRE_EMAIL@exemple.fr` par l'adresse e-mail que vous utiliserez pour la console.
   - Cliquez sur **Run**. Le message doit indiquer un succès (« Success. No rows returned »).
4. **Créer votre compte administrateur** : menu **Authentication** → **Users** → **Add user** → **Create new user**.
   - Même adresse e-mail que dans l'étape précédente, et un mot de passe solide.
   - Cochez **Auto Confirm User** si la case existe.
5. **Fermer les inscriptions** : **Authentication** → **Sign In / Providers** (ou **Settings**) → désactivez **Allow new users to sign up**.
   Même si quelqu'un créait un compte, il ne pourrait rien faire (seules les adresses de la table `admins` ont des droits), mais autant fermer la porte.
6. **Récupérer les clés** : **Project Settings** → **API Keys** (et **Data API** pour l'URL). Notez :
   - l'**URL du projet** : `https://xxxxxxxx.supabase.co`
   - la clé **publishable** : `sb_publishable_…` (publique, elle va dans le site)
   - la clé **secret** : `sb_secret_…` (**secrète**, elle ne va que dans GitHub, jamais dans le site)

   Si votre projet n'affiche que les anciennes clés, utilisez `anon` à la place de *publishable* et `service_role` à la place de *secret*.

### 3. Relier le site à la base

1. Sur GitHub, dans votre dépôt, ouvrez `docs/config.js` et cliquez sur le **crayon** (Edit).
2. Remplacez :
   - `https://XXXX.supabase.co` par l'URL de votre projet ;
   - `sb_publishable_XXXX` par votre clé **publishable** ;
   - `VOTRE_NOM` (dans l'adresse GitHub) par votre nom d'utilisateur GitHub.
3. **Commit changes**.

### 4. Donner la clé secrète au collecteur

1. Dans le dépôt : **Settings** → **Secrets and variables** → **Actions** → **New repository secret**.
2. Créez deux secrets :
   - `SUPABASE_URL` = l'URL du projet
   - `SUPABASE_SECRET_KEY` = la clé **secret**
3. (Facultatif) Onglet **Variables** → `MIN_SOURCES` = `10` si la file de propositions est trop chargée (5 par défaut).

### 5. Publier le site

1. Dans le dépôt : **Settings** → **Pages**.
2. **Source** : *Deploy from a branch*. **Branch** : `main`, dossier **`/docs`** → **Save**.
3. Après une à deux minutes, l'adresse s'affiche en haut de la page :
   `https://ibfar.github.io/globe-geopolitique/`
   - Globe : cette adresse
   - Console : la même suivie de `admin.html`

### 6. Lancer la première collecte

1. Onglet **Actions** du dépôt. Si GitHub le demande, acceptez d'activer les workflows.
2. Cliquez sur **Collecte GDELT** → **Run workflow** → **Run workflow**.
3. Au bout d'une minute, la ligne doit être verte. En cliquant dessus, vous verrez par exemple `Lot 20261211143000 : 23 candidates -> {'new': 23, …}`.
4. Ouvrez la console (`…/admin.html`), connectez-vous : les propositions sont là.

Ensuite, la collecte tourne seule toutes les 15 minutes (GitHub peut la décaler de quelques minutes aux heures chargées).

### 7. Installer l'application sur un téléphone

Ouvrez l'adresse du globe sur le téléphone, puis :
- **Android (Chrome)** : bouton de téléchargement en haut du globe, ou menu ⋮ → *Installer l'application*.
- **iPhone (Safari)** : bouton **Partager** → *Sur l'écran d'accueil*.

L'icône « Globe » apparaît avec les autres applications et s'ouvre en plein écran.

---

## Entretien

- **Mettre à jour le site** : modifiez ou remplacez les fichiers dans le dépôt GitHub ; le site se met à jour en une à deux minutes.
- **60 jours sans modification du dépôt** : GitHub met en pause les tâches programmées des dépôts publics. Il suffit alors de cliquer sur **Enable workflow** dans l'onglet Actions (ou de modifier n'importe quel fichier de temps en temps).
- **Supabase gratuit** met en pause un projet sans activité pendant une semaine. La collecte écrit dans la base toutes les 15 minutes, ce qui le garde actif. Si jamais il est mis en pause, bouton **Resume project** dans Supabase : les données sont conservées.
- **Clé secrète** : si vous pensez qu'elle a fuité, régénérez-la dans Supabase (API Keys) et mettez à jour le secret GitHub.
- **Ajouter un administrateur** : créez-lui un compte (Authentication → Users), puis dans SQL Editor :
  `insert into admins(email) values ('son.adresse@exemple.fr');`

## Contenu du dépôt

| Fichier | Rôle |
|---|---|
| `docs/index.html` | Globe public : lit les événements publiés et les notes pays dans Supabase |
| `docs/admin.html` | Console : connexion, validation, notes pays, ajout manuel |
| `docs/config.js` | Adresse de la base et clé publique |
| `docs/manifest.webmanifest`, `docs/icons/` | Installation sur l'écran d'accueil |
| `docs/countries.json` | Pays de la carte et leur point central (menu « Placer sur un pays ») |
| `supabase/schema.sql` | Tables, règles de sécurité, fonctions de collecte et de validation |
| `collector/gdelt.py` | Lecture et regroupement des lots GDELT |
| `collector/collector.py` | Envoi des propositions à Supabase |
| `.github/workflows/collect.yml` | Planification toutes les 15 minutes |

## Sécurité

- Les visiteurs ne peuvent **lire** que les événements publiés et les notes pays. Les propositions, les événements retirés et l'historique de collecte leur sont invisibles.
- Seuls les comptes dont l'adresse figure dans la table `admins` peuvent valider, modifier ou supprimer.
- La collecte utilise la clé secrète, stockée uniquement dans les secrets GitHub.
