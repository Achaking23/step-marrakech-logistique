# Eaux usées traitées de Marrakech : simulateur logistique

Application du projet étudiant (EMSI Marrakech) : livrer les eaux usées traitées de la station d'épuration (STEP) à des industriels, par camions-citernes.

Deux volets dans la même application :

- **Supply chain** : tournées, horaires, réservoir et coûts.
- **Développement durable** (`/developpement-durable`) : eau préservée, CO₂ émis et évité, sept cas comparés.

Changez la demande, le nombre de camions ou le prix du gazole. L'application recalcule les tournées, les horaires, le réservoir et les coûts.

## Lancer sur son ordinateur

    pip install -r requirements.txt
    streamlit run streamlit_app.py

## Mettre en ligne avec Streamlit Community Cloud

1. Ouvrir https://share.streamlit.io et se connecter avec GitHub.
2. Cliquer sur « Create app », puis choisir ce dépôt, la branche `main` et le fichier `streamlit_app.py`.
3. Cliquer sur « Deploy ».
4. Dans « Share », rendre l'application publique pour que le lien marche sans invitation.

## Fichiers

| Fichier | Rôle |
|---|---|
| `streamlit_app.py` | Point d'entrée et menu |
| `supply_chain.py` | Interface du volet supply chain |
| `developpement_durable.py` | Interface du volet développement durable |
| `impact.py` | Calculs d'eau, de CO₂ et de coût du volet développement durable |
| `ui.py` | Affichage commun |
| `core.py` | Calculs : distances OSRM, optimisation OR-Tools, horaires, réservoir, coûts |
| `osrm_report.json` | Distances du rapport, utilisées si OSRM ne répond pas |
| `test_core.py`, `test_impact.py` | Tests (`pip install pytest`, puis `pytest`) |
| `export_results.py` | Exporte tous les résultats dans `results.json` |

## À savoir

- Chaque visiteur a sa propre copie des clients. Rien n'est enregistré sur le serveur.
- Les demandes sont des estimations à confirmer par audit, et les entreprises citées n'ont pas confirmé leur participation.
- Un arrêt livre au moins 3 m³. Les temps de trajet OSRM sont majorés de 50 % dans les horaires.
- Le point de chargement de la STEP reste à confirmer.
