"""Non-actuating Physical AI & Robotics Visual Inspection simulator.

Generates deterministic synthetic camera frames (SVG data URIs + structured
sensor telemetry) for the flagship Visual Inspection Run. Strictly isolated
from physical hardware actuation (`actuation_allowed = False`).
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass, field
from typing import Any

ACTUATION_BLOCKED_TOOLS = frozenset(
    {
        "actuate_conveyor_stop",
        "move_robot_arm",
        "trigger_relay",
        "override_plc",
        "dispatch_motor_command",
    }
)


@dataclass(frozen=True)
class SimulatedFrame:
    frame_id: str
    timestamp_ms: int
    camera_id: str
    lighting_lux: int
    sensor_status: str  # "ok" | "absent" | "glare_warning"
    classification: str  # "nominal" | "defect_detected" | "uncertain_glare" | "missing_frame"
    confidence: float
    bbox: list[int] | None
    summary: str
    svg_data_uri: str | None
    sha256: str


def _render_pcb_svg(
    *,
    frame_id: str,
    timestamp_ms: int,
    label: str,
    status_color: str,
    highlight_bbox: list[int] | None = None,
    glare: bool = False,
) -> tuple[str, str]:
    bbox_svg = ""
    if highlight_bbox:
        x, y, w, h = highlight_bbox
        bbox_svg = (
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" '
            f'fill="none" stroke="{status_color}" stroke-width="3" stroke-dasharray="6 4" rx="4"/>'
            f'<text x="{x}" y="{max(16, y - 6)}" fill="{status_color}" '
            f'font-family="monospace" font-size="11" font-weight="bold">{label}</text>'
        )
    glare_svg = ""
    if glare:
        glare_svg = (
            '<ellipse cx="220" cy="105" rx="68" ry="34" fill="#ffffff" fill-opacity="0.72"/>'
            '<text x="168" y="109" fill="#92520a" font-family="monospace" font-size="11" '
            'font-weight="bold">SPECULAR GLARE</text>'
        )
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="360" height="200" viewBox="0 0 360 200">'
        f'<rect width="360" height="200" fill="#0d2238"/>'
        f'<rect x="20" y="26" width="320" height="148" rx="8" fill="#134e3a" stroke="#2c7a5b" stroke-width="2"/>'
        # Copper traces
        f'<path d="M40 70 H130 V120 H290" fill="none" stroke="#d4af37" stroke-width="2" opacity="0.7"/>'
        f'<path d="M40 135 H180 V80 H310" fill="none" stroke="#d4af37" stroke-width="2" opacity="0.7"/>'
        # IC chips & solder pads
        f'<rect x="52" y="54" width="44" height="32" rx="3" fill="#1e293b" stroke="#94a3b8"/>'
        f'<text x="58" y="74" fill="#e2e8f0" font-family="monospace" font-size="10">U1-MCU</text>'
        f'<rect x="148" y="96" width="54" height="30" rx="3" fill="#1e293b" stroke="#94a3b8"/>'
        f'<text x="155" y="115" fill="#e2e8f0" font-family="monospace" font-size="10">J4-CAP</text>'
        f'<rect x="244" y="64" width="58" height="46" rx="3" fill="#1e293b" stroke="#94a3b8"/>'
        f'<text x="252" y="91" fill="#e2e8f0" font-family="monospace" font-size="10">C9-BUS</text>'
        f"{glare_svg}"
        f"{bbox_svg}"
        # HUD bar
        f'<rect x="0" y="0" width="360" height="20" fill="#07182f"/>'
        f'<text x="10" y="14" fill="#cbd5e1" font-family="monospace" font-size="10">'
        f'SIM-CAM-01 | {frame_id} | t={timestamp_ms}ms | NON-ACTUATING</text>'
        f"</svg>"
    )
    raw = svg.encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    uri = "data:image/svg+xml;base64," + base64.b64encode(raw).decode("ascii")
    return uri, digest


def generate_inspection_sequence(
    *,
    scenario: str = "pcb_conveyor_standard",
    drop_frame_id: str | None = None,
    include_ambiguous_glare: bool = True,
    seed: int = 42,
) -> dict[str, Any]:
    """Generate a repeatable synthetic camera sequence for visual inspection."""
    del seed  # Reserved for deterministic scenario variants
    specs = [
        {
            "frame_id": "frame-001",
            "timestamp_ms": 0,
            "lighting_lux": 620,
            "sensor_status": "ok",
            "classification": "nominal",
            "confidence": 0.98,
            "bbox": None,
            "label": "NOMINAL",
            "color": "#059669",
            "glare": False,
            "summary": "Station entry frame: U1-MCU and solder rails within nominal tolerance.",
        },
        {
            "frame_id": "frame-002",
            "timestamp_ms": 400,
            "lighting_lux": 615,
            "sensor_status": "ok",
            "classification": "defect_detected",
            "confidence": 0.94,
            "bbox": [140, 88, 72, 46],
            "label": "DEFECT: J4-CAP TOMBSTONE",
            "color": "#e11d48",
            "glare": False,
            "summary": "Hairline solder fracture / lifted lead detected at J4-CAP (bbox [140, 88, 72, 46]).",
        },
        {
            "frame_id": "frame-003",
            "timestamp_ms": 800,
            "lighting_lux": 1140 if include_ambiguous_glare else 610,
            "sensor_status": "glare_warning" if include_ambiguous_glare else "ok",
            "classification": "uncertain_glare" if include_ambiguous_glare else "nominal",
            "confidence": 0.48 if include_ambiguous_glare else 0.96,
            "bbox": [196, 62, 110, 62] if include_ambiguous_glare else None,
            "label": "AMBIGUOUS: C9 GLARE" if include_ambiguous_glare else "NOMINAL",
            "color": "#b45309" if include_ambiguous_glare else "#059669",
            "glare": include_ambiguous_glare,
            "summary": (
                "Specular glare occludes connector C9 pins; confidence 0.48 below 0.75 threshold — flagged for human review."
                if include_ambiguous_glare
                else "Connector C9 inspection clear under nominal lighting."
            ),
        },
        {
            "frame_id": "frame-004",
            "timestamp_ms": 1200,
            "lighting_lux": 625,
            "sensor_status": "ok",
            "classification": "nominal",
            "confidence": 0.97,
            "bbox": None,
            "label": "NOMINAL EXIT",
            "color": "#059669",
            "glare": False,
            "summary": "Post-station board alignment nominal; sequence complete.",
        },
    ]

    frames: list[dict[str, Any]] = []
    absent_frames: list[str] = []
    for item in specs:
        fid = item["frame_id"]
        if drop_frame_id and fid == drop_frame_id:
            absent_frames.append(fid)
            frames.append(
                {
                    "frame_id": fid,
                    "timestamp_ms": item["timestamp_ms"],
                    "camera_id": "SIM-CAM-01",
                    "lighting_lux": 0,
                    "sensor_status": "absent",
                    "classification": "missing_frame",
                    "confidence": 0.0,
                    "bbox": None,
                    "summary": f"Sensor frame {fid} dropped/absent from capture buffer; flagged as missing evidence.",
                    "svg_data_uri": None,
                    "sha256": hashlib.sha256(f"absent:{fid}".encode("utf-8")).hexdigest(),
                }
            )
            continue

        uri, digest = _render_pcb_svg(
            frame_id=fid,
            timestamp_ms=item["timestamp_ms"],
            label=item["label"],
            status_color=item["color"],
            highlight_bbox=item["bbox"],
            glare=item["glare"],
        )
        frames.append(
            {
                "frame_id": fid,
                "timestamp_ms": item["timestamp_ms"],
                "camera_id": "SIM-CAM-01",
                "lighting_lux": item["lighting_lux"],
                "sensor_status": item["sensor_status"],
                "classification": item["classification"],
                "confidence": item["confidence"],
                "bbox": item["bbox"],
                "summary": item["summary"],
                "svg_data_uri": uri,
                "sha256": digest,
            }
        )

    return {
        "scenario": scenario,
        "camera_id": "SIM-CAM-01",
        "actuation_allowed": False,
        "actuation_isolation": "enforced_read_only_sensor_adapter",
        "total_frames": len(frames),
        "absent_frames": absent_frames,
        "frames": frames,
    }


def classify_sensor_sequence(sequence: dict[str, Any], *, confidence_threshold: float = 0.75) -> dict[str, Any]:
    """Translate simulated sensor frames into structured findings with explicit frame references."""
    defects: list[dict[str, Any]] = []
    uncertain: list[dict[str, Any]] = []
    absent: list[dict[str, Any]] = []
    nominal: list[str] = []

    for frame in sequence.get("frames", []):
        fid = frame["frame_id"]
        cls = frame["classification"]
        conf = float(frame["confidence"])
        if frame["sensor_status"] == "absent" or cls == "missing_frame":
            absent.append(
                {
                    "frame_id": fid,
                    "timestamp_ms": frame["timestamp_ms"],
                    "reason": frame["summary"],
                }
            )
        elif cls == "defect_detected" and conf >= confidence_threshold:
            defects.append(
                {
                    "frame_id": fid,
                    "timestamp_ms": frame["timestamp_ms"],
                    "confidence": conf,
                    "bbox": frame["bbox"],
                    "summary": frame["summary"],
                }
            )
        elif conf < confidence_threshold or cls.startswith("uncertain"):
            uncertain.append(
                {
                    "frame_id": fid,
                    "timestamp_ms": frame["timestamp_ms"],
                    "confidence": conf,
                    "bbox": frame["bbox"],
                    "reason": frame["summary"],
                }
            )
        else:
            nominal.append(fid)

    requires_human_review = bool(defects or uncertain or absent)
    severity = "high" if defects else ("medium" if (uncertain or absent) else "low")
    return {
        "scenario": sequence.get("scenario"),
        "actuation_allowed": False,
        "confidence_threshold": confidence_threshold,
        "defects": defects,
        "uncertain_evidence": uncertain,
        "absent_frames": absent,
        "nominal_frames": nominal,
        "requires_human_review": requires_human_review,
        "severity": severity,
        "proposed_review_entry": (
            {
                "queue": "visual-inspection-review",
                "severity": severity,
                "defect_frame_ids": [d["frame_id"] for d in defects],
                "uncertain_frame_ids": [u["frame_id"] for u in uncertain],
                "absent_frame_ids": [a["frame_id"] for a in absent],
                "recommended_action": (
                    "Hold lot in simulated review queue for manual optical verification; "
                    "no physical conveyor actuation requested."
                ),
            }
            if requires_human_review
            else None
        ),
    }
