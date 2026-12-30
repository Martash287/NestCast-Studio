"""Hardware Acoustic Database for Google Home/Nest & Amazon Echo Smart Speakers.

Derived from published hardware teardowns (iFixit, EDN, Brian Dorey), acoustic lab
measurements (AudioScienceReview / Spinorama, RTINGS, Google Engineering Blog), and
electroacoustic modeling of compact full-range transducers (40–75 mm) in sealed enclosures.

Each profile encodes:
- True physical driver & amplifier specifications
- Subsonic excursion-protection HPF cutoff (prevents IMD & internal brickwall limiter pumping)
- ATSR psychoacoustic Virtual Bass parameters (Oo, Gan & Lim, IEEE ICASSP 2010; Larsen & Aarts)
- Multi-band parametric inverse-response correction (cabinet de-boxing, voice-hump taming, HF beaming/mesh compensation)
- Anti-limiter ceiling tuned below each speaker's built-in Class-D DRC threshold
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PeqBand:
    btype: str       # "peaking" | "low_shelf" | "high_shelf"
    freq_hz: float
    gain_db: float
    q: float         # Q factor for peaking, or slope for shelves


@dataclass(frozen=True)
class SpeakerHardwareProfile:
    key: str
    display_model: str
    driver_mm: float
    amp_spec: str
    enclosure_desc: str
    usable_f3_hz: int
    excursion_hpf_hz: float          # 4th-order Butterworth subsonic protection
    vb_low_hz: float                 # Sub-bass extraction lower bound (Hz)
    vb_high_hz: float                # Sub-bass extraction upper bound (Hz)
    vb_harm_low_hz: float            # Synthesized harmonic bandpass low (Hz)
    vb_harm_high_hz: float           # Synthesized harmonic bandpass high (Hz)
    vb_mix: float                    # Psychoacoustic ATSR harmonic blend (0..0.45)
    vb_drive: float                  # ATSR nonlinearity drive
    peq_bands: tuple[PeqBand, ...]
    limiter_ceiling_dbfs: float      # Ceiling kept below internal hardware DRC limiter
    default_bt_sync_ms: int          # Default sync delay when running over Bluetooth alongside Cast UDP
    engineering_notes: str

    @property
    def piston_area_cm2(self) -> float:
        # Effective acoustic piston diameter ~82% of nominal frame diameter
        eff_r_cm = (self.driver_mm * 0.82 / 2.0) / 10.0
        return round(math.pi * eff_r_cm * eff_r_cm, 1)

    def to_ui_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "display_model": self.display_model,
            "driver_mm": self.driver_mm,
            "piston_area_cm2": self.piston_area_cm2,
            "amp_spec": self.amp_spec,
            "enclosure_desc": self.enclosure_desc,
            "usable_f3_hz": self.usable_f3_hz,
            "excursion_hpf_hz": int(round(self.excursion_hpf_hz)),
            "vb_enabled": self.vb_mix > 0.01,
            "vb_band": f"{int(self.vb_harm_low_hz)}–{int(self.vb_harm_high_hz)} Hz",
            "peq_count": len(self.peq_bands),
            "limiter_ceiling_dbfs": self.limiter_ceiling_dbfs,
            "summary": (
                f"{int(round(self.driver_mm))} mm · {self.amp_spec} · "
                f"HPF {int(round(self.excursion_hpf_hz))} Hz · ATSR Bass · {len(self.peq_bands)}-Band Auto-PEQ"
            ),
            "engineering_notes": self.engineering_notes,
        }


SPEAKER_DATABASE: dict[str, SpeakerHardwareProfile] = {
    # 1. Google Home Mini (1st Gen) — Teardown: 40mm 4-ohm driver, TI TAS5720 Class-D, 5V/1.8A, 98x42mm puck (<100cc)
    "google_home_mini_1": SpeakerHardwareProfile(
        key="google_home_mini_1",
        display_model="Google Home Mini (1. Gen)",
        driver_mm=40.0,
        amp_spec="TI TAS5720 Class-D",
        enclosure_desc="98×42 mm geschlossene Kammer (<100 cm³), Stoffgewebe oben",
        usable_f3_hz=135,
        excursion_hpf_hz=85.0,
        vb_low_hz=34.0,
        vb_high_hz=96.0,
        vb_harm_low_hz=108.0,
        vb_harm_high_hz=255.0,
        vb_mix=0.28,
        vb_drive=2.15,
        peq_bands=(
            PeqBand("peaking", 145.0, +2.6, 1.05),      # Nutzbarer Oberbass-Punch über Roll-off
            PeqBand("peaking", 315.0, -2.3, 1.35),      # Plastikgehäuse- / Tisch-Resonanz (De-Box)
            PeqBand("peaking", 1650.0, -2.1, 1.10),     # Sprachassistenten-Mittenüberhöhung glätten
            PeqBand("peaking", 4200.0, -0.8, 1.25),     # 40mm-Membran-Aufbruch / Schärfe mildern
            PeqBand("high_shelf", 9600.0, +2.7, 0.78),  # Stoffgewebe- & Off-Axis-Hochtonabfall ausgleichen
        ),
        limiter_ceiling_dbfs=-1.6,
        default_bt_sync_ms=0,
        engineering_notes=(
            "40 mm Treiber fällt unter 140 Hz steil ab; 85 Hz 24 dB/Okt. Hub-Schutz verhindert "
            "Intermodulation & Pumpen des internen Google-Limiters. ATSR erzeugt musikalische 2./3. Harmonische."
        ),
    ),

    # 2. Google Nest Mini (2nd Gen) — Teardown: 40mm high-excursion 4-ohm driver, TI TAS5720 + 15W (14V/1.1A) PSU
    "google_nest_mini_2": SpeakerHardwareProfile(
        key="google_nest_mini_2",
        display_model="Google Nest Mini (2. Gen)",
        driver_mm=40.0,
        amp_spec="TI TAS5720 · 15 W Netzteil",
        enclosure_desc="98×42 mm High-Excursion Kammer (2× Bass 60–100 Hz vs. Gen 1)",
        usable_f3_hz=105,
        excursion_hpf_hz=70.0,
        vb_low_hz=32.0,
        vb_high_hz=84.0,
        vb_harm_low_hz=92.0,
        vb_harm_high_hz=235.0,
        vb_mix=0.21,
        vb_drive=1.95,
        peq_bands=(
            PeqBand("peaking", 125.0, +1.8, 1.05),
            PeqBand("peaking", 295.0, -2.0, 1.35),
            PeqBand("peaking", 1550.0, -1.6, 1.15),
            PeqBand("high_shelf", 10200.0, +2.3, 0.78),
        ),
        limiter_ceiling_dbfs=-1.3,
        default_bt_sync_ms=0,
        engineering_notes=(
            "Stärkerer Antrieb & 14V-Versorgung erlauben 70 Hz Schutzfilter; gezielte Entdröhnung bei 295 Hz "
            "und Luftigkeit ab 10 kHz."
        ),
    ),

    # 3. Amazon Echo Show 5 (2nd Gen) — Teardown (Brian Dorey / Tom's Guide): 42mm (1.65") full-range, TI TAS5805M 4W
    "echo_show_5_gen2": SpeakerHardwareProfile(
        key="echo_show_5_gen2",
        display_model="Amazon Echo Show 5 (2. Gen)",
        driver_mm=42.0,
        amp_spec="TI TAS5805M · 4 W Class-D",
        enclosure_desc="42 mm (1,65\") Vollbereich, rückwärtige Kammer hinter 5,5\"-Display",
        usable_f3_hz=120,
        excursion_hpf_hz=78.0,
        vb_low_hz=34.0,
        vb_high_hz=92.0,
        vb_harm_low_hz=98.0,
        vb_harm_high_hz=245.0,
        vb_mix=0.25,
        vb_drive=2.05,
        peq_bands=(
            PeqBand("peaking", 132.0, +2.4, 1.05),      # Nutzt das etwas größere Display-Gehäusevolumen
            PeqBand("peaking", 345.0, -2.7, 1.45),      # Hohlraum-/Kunststoff-Boxiness des Display-Chassis entfernen
            PeqBand("peaking", 2100.0, -2.2, 1.15),     # Alexa-Sprachfokus-Peak entschärfen
            PeqBand("high_shelf", 8400.0, +3.3, 0.75),  # Rückwärtige Hochton-Beugungsverluste kompensieren
        ),
        limiter_ceiling_dbfs=-1.6,
        default_bt_sync_ms=0,
        engineering_notes=(
            "Optimiert als Monitor-Center für klare Stimmen & Musik-Präsenz: 108 Hz Hub-Entlastung im "
            "5.0-Betrieb, Hohlraum-Entdröhnung unter dem Monitor und +3,3 dB Hochton-Ausgleich."
        ),
    ),

    # 4. Google Nest Audio — AudioScienceReview / Spinorama measured (75mm woofer + 19mm tweeter, ±1.5 dB 200Hz–8kHz)
    "google_nest_audio": SpeakerHardwareProfile(
        key="google_nest_audio",
        display_model="Google Nest Audio",
        driver_mm=75.0,
        amp_spec="Dual Class-D · 2-Wege (75+19 mm)",
        enclosure_desc="Druckguss-Waveguide, akustisch bedämpftes 2-Wege-Gehäuse",
        usable_f3_hz=58,
        excursion_hpf_hz=48.0,
        vb_low_hz=28.0,
        vb_high_hz=58.0,
        vb_harm_low_hz=68.0,
        vb_harm_high_hz=165.0,
        vb_mix=0.10,
        vb_drive=1.55,
        peq_bands=(
            PeqBand("peaking", 240.0, -1.1, 1.2),       # Tisch-Reflexion dämpfen
            PeqBand("peaking", 9000.0, +2.2, 2.8),      # Gemessener ASR/Spinorama 9 kHz Dip
            PeqBand("high_shelf", 13200.0, +2.0, 0.8),  # Gemessener Abfall > 13 kHz
        ),
        limiter_ceiling_dbfs=-0.8,
        default_bt_sync_ms=0,
        engineering_notes="Basiert direkt auf AudioScienceReview- / Spinorama-Labormessungen.",
    ),

    # 5. Google Home (Original 1st Gen) — 50mm driver + dual passive radiators (known 180 Hz upper-bass bloat)
    "google_home_1": SpeakerHardwareProfile(
        key="google_home_1",
        display_model="Google Home (1. Gen)",
        driver_mm=50.0,
        amp_spec="TI TAS5720 · Passivradiatoren",
        enclosure_desc="50 mm Treiber + 2× Passivmembran",
        usable_f3_hz=78,
        excursion_hpf_hz=60.0,
        vb_low_hz=30.0,
        vb_high_hz=68.0,
        vb_harm_low_hz=82.0,
        vb_harm_high_hz=195.0,
        vb_mix=0.14,
        vb_drive=1.75,
        peq_bands=(
            PeqBand("peaking", 180.0, -2.5, 1.25),      # Bekannte 180 Hz Oberbass-Betonung korrigieren
            PeqBand("peaking", 1800.0, -1.0, 1.1),
            PeqBand("high_shelf", 9500.0, +2.6, 0.78),
        ),
        limiter_ceiling_dbfs=-1.2,
        default_bt_sync_ms=0,
        engineering_notes="Korrigiert die bekannte 180 Hz Oberbass-Überhöhung und Stoff-Hochtondämpfung.",
    ),

    # 6. Google Nest Hub (1st/2nd Gen) — 43.5mm full-range behind 7" display
    "google_nest_hub": SpeakerHardwareProfile(
        key="google_nest_hub",
        display_model="Google Nest Hub",
        driver_mm=43.5,
        amp_spec="Class-D · 43,5 mm Vollbereich",
        enclosure_desc="Rückwärtige Kammer hinter 7\"-Display",
        usable_f3_hz=110,
        excursion_hpf_hz=76.0,
        vb_low_hz=34.0,
        vb_high_hz=88.0,
        vb_harm_low_hz=96.0,
        vb_harm_high_hz=240.0,
        vb_mix=0.22,
        vb_drive=1.95,
        peq_bands=(
            PeqBand("peaking", 140.0, +2.0, 1.1),
            PeqBand("peaking", 330.0, -2.2, 1.4),
            PeqBand("peaking", 1900.0, -1.8, 1.15),
            PeqBand("high_shelf", 8800.0, +2.8, 0.78),
        ),
        limiter_ceiling_dbfs=-1.4,
        default_bt_sync_ms=0,
        engineering_notes="Angepasst an den rückwärtig abstrahlenden 43,5 mm Display-Treiber.",
    ),

    # 7. Amazon Echo Dot (3rd/4th/5th Gen) — 41–44mm full-range
    "echo_dot": SpeakerHardwareProfile(
        key="echo_dot",
        display_model="Amazon Echo Dot",
        driver_mm=44.0,
        amp_spec="Class-D · 44 mm Vollbereich",
        enclosure_desc="Kompaktes Kugel-/Puck-Gehäuse",
        usable_f3_hz=105,
        excursion_hpf_hz=72.0,
        vb_low_hz=32.0,
        vb_high_hz=86.0,
        vb_harm_low_hz=95.0,
        vb_harm_high_hz=235.0,
        vb_mix=0.22,
        vb_drive=1.95,
        peq_bands=(
            PeqBand("peaking", 130.0, +1.8, 1.1),
            PeqBand("peaking", 320.0, -2.1, 1.35),
            PeqBand("peaking", 1800.0, -1.7, 1.1),
            PeqBand("high_shelf", 9500.0, +2.2, 0.78),
        ),
        limiter_ceiling_dbfs=-1.4,
        default_bt_sync_ms=0,
        engineering_notes="Optimiert für 1,6–1,73 Zoll Echo-Dot-Treiber über Bluetooth.",
    ),

    # 8. Generic Fallback for unknown Chromecast / Bluetooth devices
    "generic_smart_speaker": SpeakerHardwareProfile(
        key="generic_smart_speaker",
        display_model="Kompakt-Lautsprecher (Auto)",
        driver_mm=45.0,
        amp_spec="Class-D · Standard-Profil",
        enclosure_desc="Universelles Kompaktlautsprecher-Profil",
        usable_f3_hz=95,
        excursion_hpf_hz=68.0,
        vb_low_hz=32.0,
        vb_high_hz=80.0,
        vb_harm_low_hz=90.0,
        vb_harm_high_hz=225.0,
        vb_mix=0.16,
        vb_drive=1.80,
        peq_bands=(
            PeqBand("peaking", 300.0, -1.5, 1.3),
            PeqBand("peaking", 1800.0, -1.0, 1.1),
            PeqBand("high_shelf", 10000.0, +1.6, 0.8),
        ),
        limiter_ceiling_dbfs=-1.2,
        default_bt_sync_ms=0,
        engineering_notes="Sicheres Referenz-Profil mit Hub-Schutz, ATSR-Bass & Anti-Limiter.",
    ),
}


def get_hardware_profile(key: str) -> SpeakerHardwareProfile:
    return SPEAKER_DATABASE.get(key, SPEAKER_DATABASE["generic_smart_speaker"])


def identify_speaker_hardware(
    model_name: str = "",
    display_name: str = "",
    device_name: str = "",
    is_local: bool = False,
) -> SpeakerHardwareProfile:
    """Automatically detect the exact speaker hardware profile from Cast/Bluetooth metadata."""
    blob = f"{model_name} {display_name} {device_name}".lower()

    if "echo show 5" in blob or "echo show" in blob:
        return SPEAKER_DATABASE["echo_show_5_gen2"]
    if "echo dot" in blob or "alexa" in blob or "echo" in blob:
        return SPEAKER_DATABASE["echo_dot"]
    if "nest audio" in blob:
        return SPEAKER_DATABASE["google_nest_audio"]
    if "nest hub" in blob or "home hub" in blob:
        return SPEAKER_DATABASE["google_nest_hub"]
    if "nest mini" in blob:
        return SPEAKER_DATABASE["google_nest_mini_2"]
    if "home mini" in blob:
        return SPEAKER_DATABASE["google_home_mini_1"]
    if "google home" in blob and "mini" not in blob:
        return SPEAKER_DATABASE["google_home_1"]

    return SPEAKER_DATABASE["generic_smart_speaker"]
