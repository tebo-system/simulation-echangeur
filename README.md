# Simulation Échangeur

Simulation **2D** de deux échangeurs à tubes ailettés côte à côte (régime permanent), avec circuit frigorigène en serpentin et flux d’air F1 / F2 / F3.

Dépôt public : [https://github.com/tebo-system/simulation-echangeur](https://github.com/tebo-system/simulation-echangeur)

## Disposition

```
        colonnes →
lignes  [ E2 4×4 ]  [ gap ]  [ E1 4×16 ]
  ↓
```

- **E2** (gauche) : 4 lignes × 4 colonnes  
- **E1** (droite) : 4 lignes × 16 colonnes  
- **Gap** entre les deux (pas de solide ; visible sur les cartes)

### Frigorigène (serpentin)

1. Entrée en **haut à gauche de E1** (ligne 1) ; parcours L→R.  
2. Demi-tour à droite → ligne 2 ; R→L jusqu’au gap.  
3. Lignes 3 puis 4 (aller-retour) jusqu’au gap.  
4. Circuit inverse dans **E2** : entrée en ligne 4 depuis le gap ; demi-tours à gauche ; **sortie en ligne 1 dans le gap**.

### Air

- **F1** : haut → bas à travers E2 (saisi ; **0 = ventilation coupée**, pas d’échange E2).  
- **F3** : bas → haut à travers E1 (saisi, défaut **200 m³/h** ; doit être > F1).  
- **F2** = F3 − F1 (dérivé) : se mélange à F1 sortant de E2.  
  Conversion interne `C [W/K] = ρ · (V̇_m3h / 3600) · cp_air` (ρ≈1,2 kg/m³, cp≈1005 J/(kg·K)).  
  Tin F3 = mélange énergétique (bilan C·T) de la sortie F1 et de F2.  
  Géométrie 3D : profondeur échangeur **8 cm** dans aires / A_ff / h ; ha distinct E2(F1) / E1(F3).

### Modèle cellulaire

Chaque cellule couple air et frigorigène. `ha` côté air reste dérivé de la
géométrie (F1/E2, F3/E1). Le long du serpentin, à ṁ constant :

1. `ρ(P,h)` via CoolProp (vapeur / homogène diphasique / liquide) ;
2. vitesse `u = ṁ/(ρ·A_i)` et temps de séjour `τ = L/u` ;
3. `h_i` tube (Dittus–Boelter) + facteur de contact (plus lent → plus d’échange) ;
4. `ha_eff` = série `ha_air` + `h_i·A_i·f(τ)` ;
5. bilan `ṁ·Δh = ha_eff·(T(h,P)−T_air)` avec palier Tsat.

Température de surface ailette / paroi (post-traitement, même index cellule) :

```
Q = ha_eff·(T_ref − T_air) = ha_air·(T_fin − T_air) = ha_tube·(T_ref − T_fin)
T_fin = T_air + (ha_eff / ha_air)·(T_ref − T_air)
```

avec `ha_tube = h_i·A_i·f(τ)`. Tracée sur le graphe Tin–Tout (air/ref conservés).

Amorçage linéaire (cp constant, `ha` air), puis itération enthalpie sur ce
parcours cellule à cellule. `T_ref` reste entre `T` amont et `T_air`.

## Entrées / sorties configurables

Via `SimulationConfig` (ou `config_from_dict`) — **sans modifier le solveur** :

| Entrée | Champ |
|--------|--------|
| Fluide (liste) | `refrigerant.fluid` — défaut **R290** (propane) ; aussi R134a, R32, R410A, R1234yf, R600a… |
| Pression circuit | `refrigerant.pressure_Pa` |
| Tin frigorigène | `refrigerant.T_in` |
| Débit massique ref. | `refrigerant.mass_flow` |
| Tin F1 | `air.T_F1_in` |
| Tin F2 | `air.T_F2_in` |
| Débit volumique F1 | `air.V_F1_m3h` — défaut **30 m³/h** (0 autorisé) → `C_F1` dérivé |
| Débit volumique F3 | `air.V_F3_m3h` — défaut **200 m³/h** → `C_F3` dérivé ; **F2 = F3 − F1** |
| Géométrie ailettes | `fin_geometry` — cellule 2×4 cm, profondeur **8 cm**, p_f=2 mm, S_t=20 mm |
| h / area air | dérivés (`air_side_ht_from_geometry`) ; override manuel de `h` possible |

| Sortie | Champ |
|--------|--------|
| Tout F3 (haut E1) | `result.outputs.T_F3_out` |
| Tout F1 (bas E2) | `result.outputs.T_F1_out` |
| Tout frigorigène | `result.outputs.T_ref_out` |

Propriétés fluide : **CoolProp** si installé ; sinon table `cp` de secours (documentée dans les logs `backend=fallback`).

## Installation (macOS — MacBook Pro)

Placer le dépôt sous le dossier `software` existant (à côté de `Bob`, `passif`, etc.) :

```bash
# Se placer d'abord dans votre dossier software, par exemple :
#   cd ~/chemin/vers/software
mkdir -p thermique
cd thermique
git clone https://github.com/tebo-system/simulation-echangeur.git
cd simulation-echangeur
```

Chemin attendu : `software/thermique/simulation-echangeur`.

### Environnement Python (venv)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Conda (alternative)

```bash
conda create -n simulation-echangeur python=3.12
conda activate simulation-echangeur
pip install -r requirements.txt
```

### CoolProp sur macOS

- En général, `pip install CoolProp` suffit (roues précompilées).  
- Si la compilation est nécessaire : installer les outils Xcode (`xcode-select --install`) et éventuellement `brew install cmake`.  
- Sans CoolProp, la simulation bascule sur la table de secours (précision réduite).

## Auto-réglage pression (liquide en L4C4)

La pression de circuit peut être inversée pour placer le **front liquide** juste en
**L4C4 d'E1** (ligne 4, colonne 4 locale E1 = cellule `(E1, col=3, row=3)` sur la
grille 16 cols ; amont serpentin = `(E1, col=4, row=3)`) :

- L4C4 **100 % liquide** : `h ≤ h_f` (`x ≈ 0`)
- cellule **amont** sur le serpentin encore diphasique/vapeur : `h > h_f`

Algorithme : résidu `f(P) = h_L4C4(P) − h_f(P)` (monotone décroissant en P) →
encadrement d’un changement de signe → **Brent** (`scipy.optimize.brentq`), puis
validation de la bande front (L4C4 liquide ∧ amont non-liquide).

```python
from simulation import SimulationConfig, tune_pressure_for_saturated_liquid

tune = tune_pressure_for_saturated_liquid(SimulationConfig())
print(tune.pressure_bar, tune.quality, tune.prev_quality, tune.front_ok, tune.message)
```

Dans Streamlit (sidebar) : bouton **Auto-régler P (liquide L4C4)** — met à jour le champ
pression et relance l’affichage avec le P trouvé.

## Dashboard interactif (Streamlit)

Interface web pour choisir les paramètres (`SimulationConfig`), lancer le solveur et afficher les cartes + le diagramme enthalpique dans le navigateur (sans dépendre uniquement d’une PNG).

```bash
chmod +x run_dashboard.sh
./run_dashboard.sh --server.port 8502
```

Équivalents :

```bash
make dashboard
# ou
streamlit run app.py
```

Puis ouvrir l’URL affichée (souvent `http://localhost:8501`).

Smoke-test hors navigateur (import + un solve + figure) :

```bash
make smoke
# ou
SIM_SMOKE=1 MPLBACKEND=Agg python app.py
```

## Lancer (affichage GUI matplotlib sur Mac)

```bash
chmod +x run.sh
./run.sh
```

Équivalents :

```bash
make run
# ou
python example.py
```

Cela ouvre les **cartes de température** (air + frigorigène, gap visible) et le **diagramme enthalpique** isobare du fluide (plage opératoire mise en évidence). Une PNG est aussi écrite dans `figures/`.

Mode sans fenêtre (CI / SSH) :

```bash
SIM_HEADLESS=1 ./run.sh
# ou
make run-headless
```

## Dépendances

Voir `requirements.txt` : `numpy`, `scipy`, `matplotlib`, `CoolProp`, `streamlit`.

## API rapide

```python
from simulation import SimulationConfig, RefrigerantInput, AirInput, solve, list_fluids

print(list_fluids())
cfg = SimulationConfig(
    refrigerant=RefrigerantInput(fluid="R290", T_in=80.0, mass_flow=0.003, pressure_Pa=16e5),
    air=AirInput(T_F1_in=-10.0, T_F2_in=18.0),
)
result = solve(cfg)
print(result.outputs)
```
