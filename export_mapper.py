"""
export_mapper.py
Exportador de mapas de montagem para EDL (CMX3600) e OTIO (OpenTimelineIO)
com suporte a múltiplas tracks (V1, V3, V4, V5).
"""
import json
from pathlib import Path
from datetime import datetime


def segundos_para_tc(seg, fps=25):
    h = int(seg // 3600)
    m = int((seg % 3600) // 60)
    s = int(seg % 60)
    f = int((seg - int(seg)) * fps)
    return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"


def gerar_edl_por_track(mapa: dict, track_nome: str, caminho: Path, fps=25):
    """Gera EDL CMX3600 para uma track especifica."""
    cortes = [c for c in mapa.get("cortes", []) if c.get("track", "V1") == track_nome]
    if not cortes:
        return None

    linhas = [
        f"TITLE: {mapa.get('titulo','Untitled')} [{track_nome}]",
        "FCM: NON-DROP FRAME",
        f"DATE: {datetime.now().strftime('%Y-%m-%d')}",
        "",
    ]
    for i, c in enumerate(cortes, 1):
        tc_in = segundos_para_tc(c.get("inicio",0), fps)
        tc_out = segundos_para_tc(c.get("fim",0), fps)
        linhas.append(f"{i:03d}  {c.get('fonte','V1')}   V     C        {tc_in} {tc_out} {tc_in} {tc_out}")
        linhas.append(f"M2   {c.get('tipo','corte').upper()} | {c.get('speaker','?')} | {c.get('descricao','')[:60]}")
        linhas.append("")

    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text("\n".join(linhas), encoding="utf-8")
    return str(caminho)


def gerar_edl_all(mapa: dict, prefixo: str, pasta: Path, fps=25):
    """Gera EDLs separados por track + um EDL geral. Retorna dict {track: caminho}."""
    tracks = {}
    for c in mapa.get("cortes", []):
        tr = c.get("track", "V1")
        tracks.setdefault(tr, []).append(c)

    saidas = {}
    for tr in sorted(tracks.keys()):
        c = pasta / f"{prefixo}_{tr}.edl"
        r = gerar_edl_por_track(mapa, tr, c, fps)
        if r:
            saidas[tr] = r

    # EDL geral
    geral = pasta / f"{prefixo}_ALL.edl"
    linhas = [f"TITLE: {mapa.get('titulo','Untitled')} [ALL]", "FCM: NON-DROP FRAME", ""]
    for i, c in enumerate(mapa.get("cortes", []), 1):
        linhas.append(f"{i:03d}  {c.get('fonte','V1')}   V     C        {segundos_para_tc(c['inicio'],fps)} {segundos_para_tc(c['fim'],fps)}")
        linhas.append(f"M2   {c['tipo'].upper()} | {c['track']} | {c['speaker']} | {c['descricao'][:50]}")
        linhas.append("")
    geral.write_text("\n".join(linhas), encoding="utf-8")
    saidas["ALL"] = str(geral)
    return saidas


def gerar_otio_multitrack(mapa: dict, caminho: Path, fps=25):
    """Gera OTIO com multiplas tracks (usa opentimelineio se disponivel, senao JSON manual)."""
    try:
        import opentimelineio as otio
    except ImportError:
        return _otio_fallback(mapa, caminho, fps)

    timeline = otio.schema.Timeline(name=mapa.get("titulo", "Untitled"))
    tracks_dict = {}
    for c in mapa.get("cortes", []):
        tr = c.get("track", "V1")
        tracks_dict.setdefault(tr, []).append(c)

    for tr in sorted(tracks_dict.keys()):
        seq = otio.schema.Sequence(name=tr, kind=otio.schema.TrackKind.Video)
        for c in sorted(tracks_dict[tr], key=lambda x: x.get("inicio",0)):
            t0, t1 = c.get("inicio",0), c.get("fim",0)
            dur = t1 - t0
            if dur <= 0: continue
            ref = otio.schema.MissingReference(name=c.get("fonte","corte"))
            clip = otio.schema.Clip(name=c.get("descricao","corte"))
            clip.media_reference = ref
            clip.source_range = otio.opentime.TimeRange(
                start_time=otio.opentime.RationalTime(t0, fps),
                duration=otio.opentime.RationalTime(dur, fps),
            )
            m = otio.schema.Marker(name=c.get("tipo","corte"), marked_range=clip.source_range,
                metadata={"speaker": c.get("speaker","?"), "fonte": c.get("fonte","V1"),
                          "principal": str(c.get("principal",False)).lower()})
            clip.markers.append(m)
            seq.append(clip)
        timeline.tracks.append(seq)

    caminho.parent.mkdir(parents=True, exist_ok=True)
    otio.adapters.write_to_file(timeline, str(caminho))
    fcpxml = caminho.with_suffix(".fcpxml")
    try:
        otio.adapters.write_to_file(timeline, str(fcpxml))
    except Exception:
        fcpxml = None
    return {"otio": str(caminho), "fcpxml": str(fcpxml) if fcpxml else None}


def _otio_fallback(mapa, caminho, fps=25):
    tracks_dict = {}
    for c in mapa.get("cortes", []):
        tr = c.get("track", "V1")
        tracks_dict.setdefault(tr, []).append(c)

    children = []
    for tr in sorted(tracks_dict.keys()):
        seq = {"OTIO_SCHEMA": "Sequence.1", "name": tr, "kind": "Video", "children": []}
        for c in sorted(tracks_dict[tr], key=lambda x: x["inicio"]):
            t0, t1 = c["inicio"], c["fim"]
            dur = t1 - t0
            if dur <= 0: continue
            seq["children"].append({
                "OTIO_SCHEMA": "Clip.1", "name": c["descricao"],
                "media_reference": {"OTIO_SCHEMA": "MissingReference.1", "name": c["fonte"]},
                "source_range": {
                    "OTIO_SCHEMA": "TimeRange.1",
                    "start_time": {"OTIO_SCHEMA": "RationalTime.1", "value": t0*fps, "rate": fps},
                    "duration": {"OTIO_SCHEMA": "RationalTime.1", "value": dur*fps, "rate": fps},
                },
                "markers": [{"OTIO_SCHEMA": "Marker.1", "name": c["tipo"],
                    "metadata": {"speaker": c["speaker"], "fonte": c["fonte"], "principal": str(c.get("principal",False)).lower()}}]
            })
        children.append(seq)

    data = {"OTIO_SCHEMA": "Timeline.1", "name": mapa.get("titulo","Untitled"),
            "tracks": {"OTIO_SCHEMA": "Stack.1", "children": children}}

    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(data, indent=2))
    return {"otio": str(caminho), "fcpxml": None}


def exportar(mapa: dict, prefixo: str, pasta: Path, fps=25):
    """Exporta tudo: EDLs por track + OTIO."""
    pasta.mkdir(parents=True, exist_ok=True)
    caminhos = {"edls": {}, "otio": None, "fcpxml": None}
    caminhos["edls"] = gerar_edl_all(mapa, prefixo, pasta, fps)
    otio_path = pasta / f"{prefixo}_MULTITRACK.otio"
    otio_res = gerar_otio_multitrack(mapa, otio_path, fps)
    caminhos["otio"] = otio_res.get("otio")
    caminhos["fcpxml"] = otio_res.get("fcpxml")
    return caminhos
