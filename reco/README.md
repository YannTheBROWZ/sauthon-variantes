# Popup « Votre chambre idéale vous attend »

Popup de recommandation de chambres et de meubles de [sauthon.com](https://www.sauthon.com), ouverte par un bouton,
par les bannières des catégories de meubles ou par tout lien vers `#trouver-ma-chambre`.

- `docs/reco/popup.js` : le code de la popup, styles compris. Il change à chaque nouvelle version, poussée à la main.
- `docs/reco/catalogue.json` : le catalogue (produits, prix, offres, disponibilité, photos), recalculé deux fois par
  jour par [.github/workflows/reco.yml](../.github/workflows/reco.yml) à partir du flux produits et des fiches du site
  (`reco/build/`). Un catalogue qui ne passe pas `verifier_catalogue.py` n'est pas publié : la version précédente reste.
- Le serveur de Sauthon copie ces deux fichiers dans <https://docs.sauthon.com/CRO/reco/>, avec la police des titres.
  Le chargeur, seule balise GTM publiée, les lit là, à la première intention du visiteur sur le bouton.
- `reco/build/input/habillage.json` reprend les dates et couleurs du calque « Plan à langer Offert » des photos du
  site ; il est mis à jour avec le code, quand ce calque change.
