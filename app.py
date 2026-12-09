#!/usr/bin/env python3
"""Dashboard Streamlit interactif pour la simulation d'échangeurs."""

from __future__ import annotations

import os
from typing import Optional

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import streamlit as st

from simulation import (
    CP_AIR_DEFAULT,
    RHO_AIR_DEFAULT,
    AirInput,
    E1,
    FinGeometry,
    HeatTransferParams,
    RefrigerantInput,
    SimulationConfig,
    SimulationResult,
    air_row_mean_path,
    air_side_ht_from_geometry,
    capacity_from_volume_m3h,
    describe_outputs,
    list_fluids,
    refrigerant_th_along_path,
    solve,
    temperatures_along_path,
)


def build_config_from_sidebar() -> SimulationConfig:
    st.sidebar.header("Paramètres de simulation")

    st.sidebar.subheader("Frigorigène")
    fluids = list_fluids()
    default_idx = fluids.index("R290") if "R290" in fluids else 0
    fluid = st.sidebar.selectbox("Fluide", fluids, index=default_idx)
    T_in = st.sidebar.number_input(
        "Tin frigorigène [°C]",
        value=80.0,
        step=0.5,
        format="%.2f",
    )
    mass_flow = st.sidebar.number_input(
        "Débit massique [kg/s]",
        value=0.003,
        min_value=1e-6,
        step=0.001,
        format="%.4f",
    )
    pressure_bar = st.sidebar.number_input(
        "Pression circuit [bar]",
        value=18.0,
        min_value=0.01,
        step=0.1,
        format="%.2f",
    )

    st.sidebar.subheader("Air")
    T_F1_in = st.sidebar.number_input(
        "Tin F1 [°C]",
        value=-10.0,
        step=0.5,
        format="%.2f",
    )
    T_F2_in = st.sidebar.number_input(
        "Tin F2 [°C]",
        value=18.0,
        step=0.5,
        format="%.2f",
    )
    st.sidebar.caption(
        "Débits volumiques air [m³/h]. En interne : "
        "C [W/K] = ρ · (V̇/3600) · cp_air avec ρ≈1,2 kg/m³, cp≈1005 J/(kg·K). "
        "F1 traverse E2 ; F2 se mélange ; F3 = F1+F2 traverse E1."
    )
    V_F1_m3h = st.sidebar.number_input(
        "V̇_F1 [m³/h] — débit volumique air F1 (E2)",
        value=30.0,
        min_value=1e-6,
        step=1.0,
        format="%.1f",
        help=(
            "Débit volumique du flux d'air F1 [m³/h]. "
            "Converti en débit-capacité C_F1 = ρ · (V̇_F1/3600) · cp_air [W/K] "
            "pour le bilan énergétique cellulaire d'E2 (F1 haut→bas)."
        ),
    )
    V_F2_m3h = st.sidebar.number_input(
        "V̇_F2 [m³/h] — débit volumique air F2 (mélange)",
        value=150.0,
        min_value=0.0,
        step=5.0,
        format="%.1f",
        help=(
            "Débit volumique du flux d'air F2 [m³/h]. "
            "C_F2 = ρ · (V̇_F2/3600) · cp_air ; F2 se mélange à la sortie F1 "
            "pour former F3 (C_F3 = C_F1 + C_F2) qui alimente E1 (bas→haut)."
        ),
    )
    # C_F dérivés (info uniquement — pas des réglages)
    C_F1_info = capacity_from_volume_m3h(float(V_F1_m3h), RHO_AIR_DEFAULT, CP_AIR_DEFAULT)
    C_F2_info = capacity_from_volume_m3h(float(V_F2_m3h), RHO_AIR_DEFAULT, CP_AIR_DEFAULT)
    st.sidebar.caption(
        f"C_F dérivés (internes) : C_F1 ≈ {C_F1_info:.2f} W/K · "
        f"C_F2 ≈ {C_F2_info:.2f} W/K · C_F3 ≈ {C_F1_info + C_F2_info:.2f} W/K"
    )

    st.sidebar.subheader("Géométrie ailettes (tôles ondulées)")
    st.sidebar.caption(
        "Cellule **2 cm** (axe air) × **4 cm** (largeur). "
        "h air dérivé de la surface développée + convection compacte "
        "(Dittus–Boelter × facteur ondulation, esprit Kays–London)."
    )
    fin_pitch_mm = st.sidebar.number_input(
        "Pas d'ailettes [mm]",
        value=2.0,
        min_value=0.2,
        step=0.1,
        format="%.2f",
    )
    fin_thickness_mm = st.sidebar.number_input(
        "Épaisseur ailette [mm]",
        value=0.1,
        min_value=0.01,
        step=0.01,
        format="%.2f",
    )
    tube_pitch_mm = st.sidebar.number_input(
        "Pas de tubes [mm]",
        value=20.0,
        min_value=1.0,
        step=1.0,
        format="%.1f",
    )
    tube_od_mm = st.sidebar.number_input(
        "Ø extérieur tube [mm] (hyp.)",
        value=5.0,
        min_value=1.0,
        step=0.5,
        format="%.1f",
        help="Non fourni dans le cahier des charges — hypothèse documentée pour A_tube et trous d'ailettes.",
    )
    corr_area = st.sidebar.slider(
        "Facteur d'aire ondulée f_aire",
        min_value=1.10,
        max_value=1.30,
        value=1.20,
        step=0.01,
        help="Aire développée / aire projetée (amplitude ondulation ≈ 0,4 mm).",
    )

    fin_geom = FinGeometry(
        fin_pitch_m=float(fin_pitch_mm) * 1e-3,
        fin_thickness_m=float(fin_thickness_mm) * 1e-3,
        tube_pitch_m=float(tube_pitch_mm) * 1e-3,
        tube_od_m=float(tube_od_mm) * 1e-3,
        corrugation_area_factor=float(corr_area),
    )
    # Face E2 = 4 colonnes (défaut géométrie modèle)
    derived_ht = air_side_ht_from_geometry(
        fin_geom,
        V_m3h=float(V_F1_m3h),
        n_cols_face=4,
    )
    st.sidebar.caption(
        f"n_fins≈{derived_ht.n_fins:.1f} · A_fins={derived_ht.A_fins*1e4:.1f} cm² · "
        f"A_tube={derived_ht.A_tube*1e4:.1f} cm² · A_tot={derived_ht.area*1e4:.1f} cm²/cell\n\n"
        f"h dérivé ≈ **{derived_ht.h:.1f}** W/(m²·K) "
        f"(Re≈{derived_ht.Re:.0f}, Nu≈{derived_ht.Nu:.2f}, U≈{derived_ht.U_max:.2f} m/s)"
    )

    override_h = st.sidebar.checkbox("Forcer h manuellement", value=False)
    if override_h:
        h = st.sidebar.number_input(
            "h air forcé [W/(m²·K)]",
            value=float(derived_ht.h),
            min_value=1e-6,
            step=5.0,
            format="%.1f",
        )
    else:
        h = derived_ht.h
    area = derived_ht.area  # toujours géométrie (pas un réglage libre)

    return SimulationConfig(
        refrigerant=RefrigerantInput(
            fluid=fluid,
            T_in=float(T_in),
            mass_flow=float(mass_flow),
            pressure_Pa=float(pressure_bar) * 1e5,
        ),
        air=AirInput(
            T_F1_in=float(T_F1_in),
            T_F2_in=float(T_F2_in),
            V_F1_m3h=float(V_F1_m3h),
            V_F2_m3h=float(V_F2_m3h),
        ),
        heat_transfer=HeatTransferParams(
            h=float(h),
            area=float(area),
            derived=derived_ht,
        ),
        fin_geometry=fin_geom,
    )


def _shared_temperature_ylim(*series: np.ndarray) -> tuple[float, float]:
    """Échelle Y commune pour comparer courbes air et frigorigène."""
    finite = np.concatenate([np.asarray(s, dtype=float).ravel() for s in series])
    finite = finite[np.isfinite(finite)]
    if finite.size == 0:
        return 0.0, 1.0
    t_min = float(finite.min())
    t_max = float(finite.max())
    if abs(t_max - t_min) < 1e-9:
        pad = 1.0
    else:
        pad = 0.05 * (t_max - t_min)
    return t_min - pad, t_max + pad


def make_results_figure(result: SimulationResult) -> plt.Figure:
    """Cartes 2D (échelle T partagée) + courbe T air/ref commune + diagramme T–h."""
    from matplotlib import colors as mcolors

    o = result.outputs
    fluid = result.fluid
    geom = result.geom
    path = result.path
    n_cells = len(path)
    cell_idx = np.arange(n_cells)
    T_air_path, T_ref_path = temperatures_along_path(result)

    # Frontière E1 → E2 le long du serpentin (première cellule E2)
    e2_start = next((i for i, cell in enumerate(path) if cell[0] != E1), None)

    h_ref_path, T_ref_th = refrigerant_th_along_path(result)
    # Même état solveur : T-plot et T–h partagent T_ref (h persisté → T(h,P))
    y_lo, y_hi = _shared_temperature_ylim(T_air_path, T_ref_path, T_ref_th)
    T_air_rows, air_labels = air_row_mean_path(result)
    air_steps = np.arange(len(T_air_rows))

    T_op_min = float(min(np.min(T_ref_th), np.min(T_air_rows), result.config.refrigerant.T_in))
    T_op_max = float(max(np.max(T_ref_th), np.max(T_air_rows), o.T_ref_out))
    margin = max(5.0, 0.25 * (T_op_max - T_op_min + 1e-6))
    T_curve_min = T_op_min - margin - 10.0
    T_curve_max = T_op_max + margin + 10.0
    T_iso, h_iso = fluid.isobar_enthalpy_curve(T_curve_min, T_curve_max)

    # Échelle couleur commune air / frigorigène (cartes 2D)
    finite_maps = np.concatenate(
        [
            result.T_air[np.isfinite(result.T_air)],
            result.T_ref[np.isfinite(result.T_ref)],
        ]
    )
    if finite_maps.size == 0:
        vmin, vmax = 0.0, 1.0
    else:
        vmin = float(finite_maps.min())
        vmax = float(finite_maps.max())
        if abs(vmax - vmin) < 1e-9:
            vmax = vmin + 1.0
    cmap = plt.cm.coolwarm.copy()
    cmap.set_bad(color="#e8e8e8")
    norm = mcolors.Normalize(vmin=vmin, vmax=vmax)

    fig = plt.figure(figsize=(14, 10), constrained_layout=True)
    gs = fig.add_gridspec(3, 2, width_ratios=[1.4, 1.0], height_ratios=[1.0, 1.0, 1.15])

    ax_map_air = fig.add_subplot(gs[0, 0])
    ax_map_ref = fig.add_subplot(gs[1, 0])
    ax_T = fig.add_subplot(gs[2, 0])
    ax_h = fig.add_subplot(gs[:, 1])

    def _map_panel(ax, data, title):
        im = ax.imshow(
            data,
            aspect="auto",
            origin="upper",
            cmap=cmap,
            norm=norm,
            interpolation="nearest",
        )
        x_gap0 = geom.e2_cols - 0.5
        x_gap1 = geom.e2_cols + geom.gap_cols - 0.5
        ax.axvline(x_gap0, color="k", lw=1.0, ls="--", alpha=0.7)
        ax.axvline(x_gap1, color="k", lw=1.0, ls="--", alpha=0.7)
        ax.set_title(title)
        ax.set_xlabel("Colonnes (E2 | gap | E1)")
        ax.set_ylabel("Lignes (1 en haut)")
        ax.set_yticks(range(geom.n_rows))
        ax.set_yticklabels([f"L{j + 1}" for j in range(geom.n_rows)])
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="°C")
        return im

    _map_panel(ax_map_air, result.T_air, "Carte air (°C) — F1↓ E2, F3↑ E1")
    _map_panel(ax_map_ref, result.T_ref, "Carte frigorigène (°C) — serpentin")

    # Une seule courbe : air + frigorigène vs même indice serpentin (ΔT visible)
    ax_T.plot(
        cell_idx,
        T_air_path,
        "o-",
        color="#264653",
        ms=3.5,
        lw=1.4,
        label="T air",
    )
    ax_T.plot(
        cell_idx,
        T_ref_path,
        "o-",
        color="#e76f51",
        ms=3.5,
        lw=1.4,
        label="T frigorigène",
    )
    if e2_start is not None:
        ax_T.axvline(
            e2_start - 0.5,
            color="k",
            lw=1.0,
            ls="--",
            alpha=0.7,
            label="E1 → E2",
        )
    ax_T.set_ylim(y_lo, y_hi)
    ax_T.set_xlabel("Indice cellule le long du serpentin (entrée → sortie)")
    ax_T.set_ylabel("Température [°C]")
    ax_T.set_title("T air & frigorigène (°C) — même indice cellule (ΔT)")
    ax_T.grid(True, alpha=0.3)
    ax_T.legend(loc="best", fontsize=8)
    # Bornes : T_ref reste du côté amont de T_air (pas de croisement cellulaire).
    # Un réchauffage local le long du serpentin reste possible si T_air non monotone.

    # --- Diagramme T–h : isobare continue + parcours bilan énergétique ---
    ax_h.plot(
        h_iso,
        T_iso,
        color="#1f4e79",
        lw=2.0,
        label=f"Isobare P={fluid.pressure_Pa / 1e5:.2f} bar",
    )
    ax_h.plot(
        h_ref_path,
        T_ref_th,
        "o-",
        color="#e76f51",
        ms=3.0,
        lw=1.6,
        label="Frigorigène (h solveur, 1 pt / cellule)",
    )
    sat = fluid.saturation_temperatures()
    if sat is not None:
        t_l, t_v = sat
        ax_h.axhline(t_l, color="#2a9d8f", ls=":", lw=1.2, label=f"Tsat≈{t_l:.1f} °C")
        if abs(t_v - t_l) > 0.05:
            ax_h.axhline(t_v, color="#2a9d8f", ls="--", lw=1.0)
        sat_h = fluid.saturation_enthalpies()
        if sat_h is not None:
            h_f, h_g = sat_h[0] / 1000.0, sat_h[1] / 1000.0
            ax_h.axvspan(h_f, h_g, color="#2a9d8f", alpha=0.08, label="Zone diphasique")

    # Air : pas d'enthalpie frigorigène — axe X supérieur = étape de parcours (8 pts)
    ax_h_air = ax_h.twiny()
    ax_h_air.plot(
        air_steps,
        T_air_rows,
        "s--",
        color="#264653",
        ms=6,
        lw=1.6,
        label="Air (moy. ligne, E2↓ puis E1↑)",
    )
    ax_h_air.set_xlim(-0.5, len(air_steps) - 0.5)
    ax_h_air.set_xticks(air_steps)
    ax_h_air.set_xticklabels(air_labels, fontsize=7, rotation=30, ha="left")
    ax_h_air.set_xlabel("Parcours air (moyenne T par ligne) — pas une enthalpie")

    th_ylo, th_yhi = _shared_temperature_ylim(T_ref_th, T_ref_path, T_air_rows)
    ax_h.set_ylim(th_ylo, th_yhi)

    ax_h.set_xlabel("Enthalpie frigorigène h [kJ/kg]")
    ax_h.set_ylabel("Température [°C]")
    ax_h.set_title(f"Diagramme T–h — {fluid.label} ({fluid.backend})")
    ax_h.grid(True, alpha=0.3)

    handles_h, labels_h = ax_h.get_legend_handles_labels()
    handles_a, labels_a = ax_h_air.get_legend_handles_labels()
    ax_h.legend(handles_h + handles_a, labels_h + labels_a, loc="best", fontsize=7)

    fig.suptitle(
        "Simulation Échangeur — E2 4×4 | gap | E1 4×16",
        fontsize=11,
    )
    return fig


def render_metrics(result: SimulationResult) -> None:
    o = result.outputs
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tout F1 (bas E2)", f"{o.T_F1_out:.2f} °C")
    c2.metric("T mélange → F3", f"{o.T_F3_in:.2f} °C")
    c3.metric("Tout F3 (haut E1)", f"{o.T_F3_out:.2f} °C")
    c4.metric("Tout frigorigène", f"{o.T_ref_out:.2f} °C")

    p1, p2, p3 = st.columns(3)
    p1.metric(
        "P frigorigène (bilan)",
        f"{o.Q_ref_W:.1f} W",
        help=(
            "Puissance échangée côté frigorigène : Σ ha·(T_ref−T_air) "
            "avec T_ref = T(h,P) (palier Tsat en diphasique). "
            ">0 si le frigorigène se refroidit."
        ),
    )
    p2.metric(
        "Puissance côté air",
        f"{o.Q_air_W:.1f} W",
        help="C_F1·ΔT_F1 + C_F3·ΔT_F3 ; >0 si l'air se réchauffe.",
    )
    p3.metric(
        "ṁ·cp·ΔT (solveur)",
        f"{o.Q_cp_W:.1f} W",
        help="Équivalent du modèle linéaire à cp constant ; peut différer de ṁ·Δh réel.",
    )


def run_solve(config: SimulationConfig) -> SimulationResult:
    return solve(config)


def main() -> None:
    st.set_page_config(
        page_title="Simulation Échangeur",
        layout="wide",
    )
    st.title("Simulation Échangeur")
    st.caption(
        "Deux échangeurs à tubes ailettés (E2 4×4 | gap | E1 4×16) — "
        "régime permanent, serpentin frigorigène + flux air F1/F2/F3. "
        "Par cellule : T_ref reste entre T amont et T_air (pas de croisement). "
        "Un réchauffage local le long du parcours est possible si T_air "
        "n'est pas monotone (géométrie serpentin E1→E2)."
    )

    config = build_config_from_sidebar()
    run_clicked = st.sidebar.button("Lancer le calcul", type="primary", use_container_width=True)

    if "result" not in st.session_state:
        st.session_state.result = None
    if "last_error" not in st.session_state:
        st.session_state.last_error = None

    if run_clicked:
        st.session_state.last_error = None
        with st.spinner("Calcul en cours…"):
            try:
                st.session_state.result = run_solve(config)
            except Exception as exc:  # noqa: BLE001 — afficher l'erreur dans l'UI
                st.session_state.result = None
                st.session_state.last_error = str(exc)

    if st.session_state.last_error:
        st.error(f"Échec du calcul : {st.session_state.last_error}")

    result: Optional[SimulationResult] = st.session_state.result
    if result is None:
        st.info("Réglez les paramètres dans la barre latérale, puis cliquez sur **Lancer le calcul**.")
        return

    st.subheader("Résultats")
    render_metrics(result)
    with st.expander("Détails fluide / bilans", expanded=False):
        st.code(describe_outputs(result))

    fig = make_results_figure(result)
    st.pyplot(fig, clear_figure=True)
    plt.close(fig)


if __name__ == "__main__":
    # Permet un smoke-test hors Streamlit : SIM_SMOKE=1 python app.py
    if os.environ.get("SIM_SMOKE") == "1":
        cfg = SimulationConfig()
        res = run_solve(cfg)
        fig = make_results_figure(res)
        assert fig is not None
        assert np.isfinite(res.outputs.T_F3_out)
        plt.close(fig)
        # Cas bas débit (3 g/s) : bornes T_ref ≥ T_air et cohérence T / T–h
        from simulation import RefrigerantInput, AirInput

        cfg_lo = SimulationConfig(
            refrigerant=RefrigerantInput(mass_flow=0.003),
            air=AirInput(T_F1_in=-10.0, T_F2_in=18.0),
        )
        res_lo = run_solve(cfg_lo)
        T_air_p, T_ref_p = temperatures_along_path(res_lo)
        h_p, T_th_p = refrigerant_th_along_path(res_lo)
        assert np.all(T_ref_p >= T_air_p - 1e-4), "T_ref < T_air at 3 g/s"
        assert float(np.max(np.abs(T_ref_p - T_th_p))) < 0.05, "T vs T–h mismatch"
        assert float(np.max(np.diff(T_ref_p))) < 0.05, "unexpected T_ref rise"
        fig2 = make_results_figure(res_lo)
        plt.close(fig2)
        print("SMOKE_OK", describe_outputs(res).splitlines()[0])
        print(
            "SMOKE_3GS_OK",
            f"T_out={res_lo.outputs.T_ref_out:.2f}",
            f"|T-Th|_max={np.max(np.abs(T_ref_p - T_th_p)):.3e}",
            f"viol={(T_ref_p < T_air_p - 1e-6).sum()}",
        )
    else:
        main()
