# Mulet à Vélo — Charleroi

Jeu rétro en 8 niveaux autour de Charleroi, jouable dans le navigateur :
https://timgame-charleroi.vercel.app

1. **Ville-Basse** — plateforme : bières, pigeons, rond-point, arrivée au stade.
2. **Le Stade** — vu de dos, 3 voies : évite les jets de bière, les joueurs au sol et les ballons.
3. **La Course des Terrils** — tape « bière » le plus vite possible pour gagner la course.
4. **Bois du Cazier** — la mine : chauves-souris, rats, galeries à pied et à vélo, jusqu'à la cage de remontée.
5. **Chez Robert la frite** — la friterie : double cuisson à la belge (1er bain blond, repos, 2e bain doré), sauces et clients qui font la file sous la pluie.
6. **Carnaval de Binche** — à vélo sur 3 bandes, esquive les oranges lancées par les Gilles.
7. **La foire** — la course aux balles : direction, hauteur, puissance, et vise les trous.
8. **La route du café** — en vieille voiture : évite les trous, ramasse les bières, klaxonne les pigeons, jusqu'au café « Bières ! ».

## Contenu
- `index.html`, `mulet.apk`, `mulet.tar.gz` : version web (pygame → WebAssembly avec pygbag).
- `source/mulet_a_velo.py` : le jeu (lancer avec `python mulet_a_velo.py`, nécessite `pygame-ce`).
- `source/build_web.py` : reconstruit la version web (`pip install pygbag`).

## Musique
« Pays de Charleroi » (paroles Jacques Bertrand, musique Louis Canivez, 1860 — domaine public),
arrangée en chiptune. Mélodie transcrite d'après l'enregistrement « Payis d' Tchålerwè » de Lucien Mahin
(Wikimedia Commons, CC BY-SA 4.0).
