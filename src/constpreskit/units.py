"""Unit conversions. Internally the package works in SI, with flows in L/min
and pressures in bar at the public interface because that is what nozzle
and pump catalogues use."""

PA_PER_BAR = 1.0e5
BAR_PER_PSI = 0.0689476
LPM_PER_GPM = 3.78541
M3S_PER_LPM = 1.0e-3 / 60.0
KW_PER_HP = 0.7457
WATER_DENSITY = 998.0  # kg/m3 near 20 °C
WATER_CP = 4.186  # kJ/(kg·K)
G = 9.80665  # m/s2


def bar_to_pa(p_bar: float) -> float:
    return p_bar * PA_PER_BAR


def psi_to_bar(p_psi: float) -> float:
    return p_psi * BAR_PER_PSI


def gpm_to_lpm(q_gpm: float) -> float:
    return q_gpm * LPM_PER_GPM


def lpm_to_m3s(q_lpm: float) -> float:
    return q_lpm * M3S_PER_LPM


def head_m_to_bar(head_m: float, density: float = WATER_DENSITY) -> float:
    return density * G * head_m / PA_PER_BAR
