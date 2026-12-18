"""Local browser prototype for filtering and selecting ECLIPSE lenses."""

import argparse
import asyncio
import json
import os
import tempfile
from pathlib import Path

import pandas as pd
import requests

from .catalogue import load_catalogue
from .images import _SAFE_TILE, download_images

PAGE_SIZE = 24
# An indicative size, not a server-provided measurement.
PREVIEW_MIB = 0.6


def filter_catalogue(
    catalogue: pd.DataFrame,
    *,
    identifier: str = "",
    grades: list[str] | None = None,
    inspection: str | None = None,
    min_score: float | None = None,
    max_radius: float | None = None,
) -> pd.DataFrame:
    """Apply the prototype's supported filters without modifying the catalogue."""
    mask = pd.Series(True, index=catalogue.index)
    if identifier.strip():
        term = identifier.strip()
        mask &= catalogue["unique_identifier"].fillna("").str.contains(
            term, case=False, regex=False
        ) | catalogue["tile_id"].fillna("").str.contains(term, case=False, regex=False)
    if grades:
        mask &= catalogue["grade"].isin(grades)
    if inspection:
        mask &= catalogue["inspection_consensus_75"].eq(inspection)
    if min_score is not None:
        mask &= pd.to_numeric(catalogue["score"], errors="coerce").ge(min_score)
    if max_radius is not None:
        mask &= pd.to_numeric(
            catalogue["source_light_effective_radius"], errors="coerce"
        ).le(max_radius)
    return catalogue.loc[mask]


def load_selection(path: Path) -> set[str]:
    """Load saved object IDs; malformed selection files are errors."""
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or any(
        not isinstance(item, str) or not item for item in data
    ):
        raise ValueError(f"Invalid selection file: {path}")
    return set(data)


def save_selection(path: Path, identifiers: set[str]) -> None:
    """Atomically save selected catalogue object IDs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as output:
        temporary = Path(output.name)
        try:
            json.dump(sorted(identifiers), output, indent=2)
            output.write("\n")
            output.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def valid_tile(value: object) -> bool:
    return isinstance(value, str) and _SAFE_TILE.fullmatch(value) is not None


def build_page(catalogue: pd.DataFrame, workspace: Path) -> None:
    """Construct a per-browser page for the local NiceGUI application."""
    from nicegui import ui

    selected_file = workspace / "selection.json"
    previews = workspace / "previews"
    selected = load_selection(selected_file)
    results = catalogue
    page_number = 0

    def persist(new_selection: set[str]) -> bool:
        nonlocal selected
        try:
            save_selection(selected_file, new_selection)
        except OSError as exc:
            ui.notify(f"Could not save selection: {exc}", type="negative", timeout=0)
            return False
        selected = new_selection
        return True

    def toggle(identifier: str) -> None:
        updated = selected.copy()
        updated.symmetric_difference_update({identifier})
        if persist(updated):
            gallery.refresh()

    def change_selection(action: str) -> None:
        ids = set(results["unique_identifier"])
        if action == "select":
            updated = selected | ids
        elif action == "clear":
            updated = selected - ids
        else:
            updated = selected ^ ids
        if persist(updated):
            gallery.refresh()

    def apply_filters() -> None:
        nonlocal results, page_number
        if radius.value is not None and radius.value < 0:
            ui.notify("Maximum radius must be non-negative", type="negative")
            return
        results = filter_catalogue(
            catalogue,
            identifier=identifier.value or "",
            grades=grades.value,
            inspection=inspection.value,
            min_score=score.value,
            max_radius=radius.value,
        )
        page_number = 0
        gallery.refresh()

    def move_page(offset: int) -> None:
        nonlocal page_number
        page_number += offset
        gallery.refresh()

    async def fetch_previews(tiles: list[str]) -> None:
        missing = [
            tile
            for tile in dict.fromkeys(tiles)
            if not (previews / tile / "rgb.png").is_file()
        ]
        if not missing:
            ui.notify("All available previews on this page are already cached.")
            return
        with ui.dialog() as dialog, ui.card().classes("w-96"):
            ui.label("Download previews?").classes("text-h6")
            ui.label(
                f"{len(missing)} images; approximately {len(missing) * PREVIEW_MIB:.1f} MiB. "
                "Actual sizes vary. Cached images are not downloaded again."
            )
            with ui.row():
                ui.button("Cancel", on_click=lambda: dialog.submit(False)).props("flat")
                ui.button("Download", on_click=lambda: dialog.submit(True))
        confirmed = await dialog
        dialog.delete()
        if not confirmed:
            return
        failures = []
        progress = ui.notification(
            "Downloading previews…", spinner=True, timeout=None, close_button=False
        )
        try:
            for index, tile in enumerate(missing, start=1):
                progress.message = f"Downloading previews: {index}/{len(missing)}"
                try:
                    await asyncio.to_thread(
                        download_images, [tile], previews, products=("rgb",)
                    )
                except (requests.RequestException, OSError, ValueError) as exc:
                    failures.append(f"{tile}: {exc}")
        finally:
            progress.dismiss()
            gallery.refresh()
        if failures:
            ui.notify(
                f"{len(failures)} preview downloads failed:\n" + "\n".join(failures),
                type="negative",
                multi_line=True,
                timeout=0,
                close_button=True,
            )
        else:
            ui.notify(f"Downloaded {len(missing)} previews.", type="positive")

    ui.add_head_html("""
        <style>
        body { background: #f4f6fa; }
        .lens-card { border: 2px solid transparent; cursor: pointer; }
        .lens-card.selected { border-color: #2563eb; background: #eff6ff; }
        .lens-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; }
        </style>
    """)
    with ui.header().classes("items-center bg-slate-900"):
        ui.button(icon="menu", on_click=lambda: drawer.toggle()).props(
            'flat round aria-label="Toggle filters"'
        )
        ui.icon("blur_on", size="sm")
        ui.label("Euclid Lens Explorer").classes("text-h6")
        ui.label("Prototype").classes("text-xs bg-blue-800 rounded px-2 py-1")

    with ui.left_drawer(value=True).classes("bg-white p-4").props("bordered") as drawer:
        with ui.row().classes("w-full items-center justify-between"):
            ui.label("Filters").classes("text-h6")
            ui.button(icon="close", on_click=drawer.hide).props(
                'flat round aria-label="Close filters"'
            )
        identifier = ui.input("Object or tile ID").classes("w-full").props("clearable")
        grades = (
            ui.select(
                sorted(catalogue["grade"].dropna().astype(str).unique()),
                label="Grade",
                multiple=True,
            )
            .classes("w-full")
            .props("use-chips clearable")
        )
        inspection = (
            ui.select(
                sorted(
                    catalogue["inspection_consensus_75"].dropna().astype(str).unique()
                ),
                label="Model inspection",
            )
            .classes("w-full")
            .props("clearable")
        )
        score = ui.number("Minimum lens score").classes("w-full").props("clearable")
        radius = (
            ui.number("Maximum source radius (arcsec)", min=0)
            .classes("w-full")
            .props("clearable")
        )
        ui.button("Apply filters", on_click=apply_filters, icon="search").classes(
            "w-full"
        )
        ui.label(
            "A blank filter matches all values, including missing measurements."
        ).classes("text-xs text-slate-500")

    @ui.refreshable
    def gallery() -> None:
        total = len(results)
        pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
        subset = results.iloc[page_number * PAGE_SIZE : (page_number + 1) * PAGE_SIZE]
        matched_selected = len(selected & set(results["unique_identifier"]))
        with ui.column().classes("w-full gap-4"):
            with ui.row().classes("w-full items-center justify-between"):
                with ui.column().classes("gap-0"):
                    ui.label("Explore lens candidates").classes("text-h5 font-bold")
                    ui.label(
                        f"{total:,} matching · {matched_selected:,} selected in results · "
                        f"{len(selected):,} selected overall"
                    ).classes("text-slate-600")
                ui.label(f"Page {page_number + 1} of {pages}").classes("text-slate-600")
            with ui.row().classes("items-center"):
                ui.button(
                    "Select all matching", on_click=lambda: change_selection("select")
                ).props("outline")
                ui.button(
                    "Clear matching", on_click=lambda: change_selection("clear")
                ).props("outline")
                ui.button(
                    "Invert matching", on_click=lambda: change_selection("invert")
                ).props("outline")
                ui.button("Previous", on_click=lambda: move_page(-1)).props(
                    "flat"
                ).set_enabled(page_number > 0)
                ui.button("Next", on_click=lambda: move_page(1)).props(
                    "flat"
                ).set_enabled(page_number + 1 < pages)
            tiles = [tile for tile in subset["tile_id"] if valid_tile(tile)]
            ui.button(
                "Download previews for this page",
                icon="download",
                on_click=lambda: fetch_previews(tiles),
            ).props("outline")
            ui.label(
                "Click a card to toggle selection. Previews are only downloaded after confirmation."
            ).classes("text-sm text-slate-600")
            if not total:
                ui.label("No lenses match these filters.").classes("text-slate-500")
            with ui.element("div").classes("lens-grid w-full"):
                for row in subset.itertuples(index=False):
                    object_id = row.unique_identifier
                    tile = row.tile_id
                    is_selected = object_id in selected
                    with (
                        ui.card()
                        .classes(
                            f"lens-card p-2 gap-2 {'selected' if is_selected else ''}"
                        )
                        .props(
                            f"role=button tabindex=0 aria-pressed={'true' if is_selected else 'false'}"
                        )
                        .on("click", lambda _, value=object_id: toggle(value))
                        .on("keydown.enter", lambda _, value=object_id: toggle(value))
                        .on(
                            "keydown.space.prevent",
                            lambda _, value=object_id: toggle(value),
                        )
                    ):
                        if valid_tile(tile) and (previews / tile / "rgb.png").is_file():
                            ui.image(f"/lens-previews/{tile}/rgb.png").classes("w-full")
                        else:
                            with ui.element("div").classes(
                                "w-full h-40 bg-slate-100 flex items-center justify-center"
                            ):
                                ui.label(
                                    "Preview not downloaded"
                                    if valid_tile(tile)
                                    else "No tile available"
                                ).classes("text-xs text-slate-500")
                        ui.label(object_id).classes("font-semibold text-sm break-all")
                        ui.label(
                            f"Grade {row.grade if pd.notna(row.grade) else '—'}"
                            f" · {'Selected' if is_selected else 'Not selected'}"
                        ).classes("text-xs text-slate-600")

    gallery()


def main() -> None:
    parser = argparse.ArgumentParser(description="Explore a local ECLIPSE catalogue")
    parser.add_argument("catalogue", type=Path, help="Downloaded catalogue ZIP")
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path.home() / ".euclid-lens-fetch",
        help="Directory for cached previews and saved selection",
    )
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()

    try:
        from nicegui import app, ui
    except ImportError as exc:
        raise SystemExit(
            "Install the GUI extra: pip install 'euclid-lens-fetch[gui]'"
        ) from exc

    catalogue = load_catalogue(args.catalogue)
    required = {
        "unique_identifier",
        "tile_id",
        "grade",
        "inspection_consensus_75",
        "score",
        "source_light_effective_radius",
    }
    missing = required - set(catalogue.columns)
    if missing:
        parser.error(
            f"Catalogue is missing required columns: {', '.join(sorted(missing))}"
        )
    if catalogue["unique_identifier"].duplicated().any() or any(
        not isinstance(value, str) or not value.strip()
        for value in catalogue["unique_identifier"]
    ):
        parser.error("Catalogue object identifiers must be non-empty and unique")
    args.workspace.mkdir(parents=True, exist_ok=True)
    preview_dir = args.workspace / "previews"
    preview_dir.mkdir(exist_ok=True)
    load_selection(args.workspace / "selection.json")
    app.add_media_files("/lens-previews", preview_dir)

    @ui.page("/")
    def page() -> None:
        build_page(catalogue, args.workspace)

    ui.run(host="127.0.0.1", port=args.port, reload=False, title="Euclid Lens Explorer")


if __name__ == "__main__":
    main()
