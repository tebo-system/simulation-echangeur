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
    AirInput,
    E1,
    HeatTransferParams,
    RefrigerantInput,
    SimulationConfig,
    SimulationResult,
    describe_outputs,
    list_fluids,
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
        value=5.0,
        step=0.5,
        format="%.2f",
    )
    mass_flow = st.sidebar.number_input(
        "Débit massique [kg/s]",
        value=0.03,
        min_value=1e-6,
        step=0.005,
        format="%.4f",
    )
    pressure_bar = st.sidebar.number_input(
        "Pression circuit [bar]",
        value=5.0,
        min_value=0.01,
        step=0.1,
        format="%.2f",
    )

    st.sidebar.subheader("Air")
    T_F1_in = st.sidebar.number_input(
        "Tin F1 [°C]",
        value=35.0,
        step=0.5,
        format="%.2f",
    )
    T_F2_in = st.sidebar.number_input(
        "Tin F2 [°C]",
        value=28.0,
        step=0.5,
        format="%.2f",
    )
    C_F1 = st.sidebar.number_input(
        "C_F1 = ṁ·cp [W/K]",
        value=25.0,
        min_value=1e-6,
        step=1.0,
        format="%.2f",
    )
    C_F2 = st.sidebar.number_input(
        "C_F2 = ṁ·cp [W/K]",
        value=15.0,
        min_value=0.0,
        step=1.0,
        format="%.2f",
    )

    st.sidebar.subheader("Transfert thermique")
    h = st.sidebar.number_input(
        "Coefficient h [W/(m²·K)]",
        value=80.0,
        min_value=1e-6,
        step=5.0,
        format="%.1f",
    )
    area = st.sidebar.number_input(
        "Surface cellule area [m²]",
        value=0.02,
        min_value=1e-6,
        step=0.005,
        format="%.4f",
    )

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
            C_F1=float(C_F1),
            C_F2=float(C_F2),
        ),
        heat_transfer=HeatTransferParams(h=float(h), area=float(area)),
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
    """Courbes T cellulaire (air + frigorigène, même échelle Y) + diagramme enthalpique."""
    o = result.outputs
    fluid = result.fluid
    path = result.path
    n_cells = len(path)
    cell_idx = np.arange(n_cells)
    T_air_path, T_ref_path = temperatures_along_path(result)
    y_lo, y_hi = _shared_temperature_ylim(T_air_path, T_ref_path)

    # Frontière E1 → E2 le long du serpentin (première cellule E2)
    e2_start = next((i for i, cell in enumerate(path) if cell[0] != E1), None)

    T_op_min = min(result.config.refrigerant.T_in, o.T_ref_out)
    T_op_max = max(result.config.refrigerant.T_in, o.T_ref_out)
    margin = max(5.0, 0.25 * (T_op_max - T_op_min + 1e-6))
    T_curve_min = T_op_min - margin - 10.0
    T_curve_max = T_op_max + margin + 10.0
    T_iso, h_iso = fluid.isobar_enthalpy_curve(T_curve_min, T_curve_max)
    h_in = float(np.asarray(fluid.enthalpy(result.config.refrigerant.T_in))) / 1000.0
    h_out = float(np.asarray(fluid.enthalpy(o.T_ref_out))) / 1000.0

    fig = plt.figure(figsize=(14, 8), constrained_layout=True)
    gs = fig.add_gridspec(2, 2, width_ratios=[1.4, 1.0])

    ax_air = fig.add_subplot(gs[0, 0])
    ax_ref = fig.add_subplot(gs[1, 0], sharex=ax_air)
    ax_h = fig.add_subplot(gs[:, 1])

    # Haut : variation T air — un point par cellule (ordre serpentin, colocated)
    ax_air.plot(
        cell_idx,
        T_air_path,
        "o-",
        color="#264653",
        ms=3.5,
        lw=1.4,
        label="T air (par cellule)",
    )
    if e2_start is not None:
        ax_air.axvline(e2_start - 0.5, color="k", lw=1.0, ls="--", alpha=0.7)
    ax_air.set_ylim(y_lo, y_hi)
    ax_air.set_ylabel("Température [°C]")
    ax_air.set_title("Variation T air (°C) — 1 point / cellule (ordre serpentin)")
    ax_air.grid(True, alpha=0.3)
    ax_air.legend(loc="best", fontsize=8)

    # Bas : évolution T frigorigène — un point par cellule le long du serpentin
    ax_ref.plot(
        cell_idx,
        T_ref_path,
        "o-",
        color="#e76f51",
        ms=3.5,
        lw=1.4,
        label="T frigorigène (par cellule)",
    )
    if e2_start is not None:
        ax_ref.axvline(
            e2_start - 0.5,
            color="k",
            lw=1.0,
            ls="--",
            alpha=0.7,
            label="E1 → E2",
        )
    ax_ref.set_ylim(y_lo, y_hi)
    ax_ref.set_xlabel("Indice cellule le long du serpentin (entrée → sortie)")
    ax_ref.set_ylabel("Température [°C]")
    ax_ref.set_title("Diagramme T frigorigène (°C) — 1 point / cellule")
    ax_ref.grid(True, alpha=0.3)
    ax_ref.legend(loc="best", fontsize=8)

    ax_h.plot(
        h_iso,
        T_iso,
        color="#1f4e79",
        lw=2.0,
        label=f"Isobare P={fluid.pressure_Pa / 1e5:.2f} bar",
    )
    T_band = np.linspace(T_op_min, T_op_max, 50)
    h_band = np.asarray(fluid.enthalpy(T_band), dtype=float) / 1000.0
    ax_h.fill_betweenx(
        T_band,
        h_band.min() - 5,
        h_band.max() + 5,
        color="#f4a261",
        alpha=0.25,
        label="Plage opératoire",
    )
    ax_h.plot(
        [h_in, h_out],
        [result.config.refrigerant.T_in, o.T_ref_out],
        "o-",
        color="#e76f51",
        lw=2,
        label="Entrée → sortie",
    )
    sat = fluid.saturation_temperatures()
    if sat is not None:
        t_l, t_v = sat
        ax_h.axhline(t_l, color="#2a9d8f", ls=":", lw=1.2, label=f"Tsat≈{t_l:.1f} °C")
        if abs(t_v - t_l) > 0.05:
            ax_h.axhline(t_v, color="#2a9d8f", ls="--", lw=1.0)

    ax_h.set_xlabel("Enthalpie h [kJ/kg]")
    ax_h.set_ylabel("Température [°C]")
    ax_h.set_title(f"Diagramme enthalpique — {fluid.label} ({fluid.backend})")
    ax_h.grid(True, alpha=0.3)
    ax_h.legend(loc="best", fontsize=8)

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
        "régime permanent, serpentin frigorigène + flux air F1/F2/F3."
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
        print("SMOKE_OK", describe_outputs(res).splitlines()[0])
    else:
        main()
