# Développement

*[Retour au README](../README.md)*

```sh
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt ruff
pytest && ruff check . && ruff format --check .
```

`planner.py` et `energy.py` n'importent rien de Home Assistant : les règles de
planification et de calcul se testent seules, dans `tests/test_planner.py` et
`tests/test_energy.py`.

## Versions

Les versions suivent les [Conventional Commits](https://www.conventionalcommits.org/) :
`feat:` fait monter la version mineure, `fix:` le correctif. À chaque push sur
`main`, [release-please](https://github.com/googleapis/release-please) tient à
jour une pull request de version (journal des modifications et version du
`manifest.json`) ; la fusionner crée l'étiquette et publie la version GitHub que
le Marketplace (ou HACS) propose.

Release-please utilise le jeton du secret `RELEASE_PLEASE_TOKEN` (un jeton
d'accès personnel avec *Contents* et *Pull requests* en lecture et écriture sur
ce dépôt) : ses pull requests lancent alors leurs vérifications tout de suite.
Sans lui, il utilise le `GITHUB_TOKEN`, dont les pull requests attendent que
quelqu'un approuve leurs workflows.
