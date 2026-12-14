"""Lightweight dark-mode Tkinter GUI for ctxslice (completely decoupled from CLI)."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ctxslice import __version__
from ctxslice.packer import PRESETS, PackResult, format_markdown, format_xml, pack_directory


def launch_gui(initial_dir: str | None = None) -> int:
    root = tk.Tk()
    root.title(f"ctxslice v{__version__} — AI Context Packer")
    root.geometry("980x640")
    root.configure(bg="#0d1117")

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", background="#0d1117", foreground="#e6edf3", fieldbackground="#161b22")
    style.configure("TButton", background="#21262d", foreground="#e6edf3", padding=6)
    style.configure("TCheckbutton", background="#0d1117", foreground="#e6edf3")
    style.configure("TLabel", background="#0d1117", foreground="#e6edf3")

    dir_var = tk.StringVar(value=str(Path(initial_dir or ".").resolve()))
    preset_var = tk.StringVar(value="review")
    fmt_var = tk.StringVar(value="markdown")
    redact_var = tk.BooleanVar(value=True)
    status_var = tk.StringVar(value="Select a folder and click Scan to load files.")

    file_vars: dict[str, tuple[tk.BooleanVar, int]] = {}
    last_rendered = {"text": ""}

    # Top bar
    top = ttk.Frame(root, padding=10)
    top.pack(fill=tk.X)
    ttk.Label(top, text="Folder:").pack(side=tk.LEFT)
    ttk.Entry(top, textvariable=dir_var, width=52).pack(side=tk.LEFT, padx=6, fill=tk.X, expand=True)

    def browse() -> None:
        chosen = filedialog.askdirectory(initialdir=dir_var.get() or ".")
        if chosen:
            dir_var.set(chosen)
            scan_folder()

    ttk.Button(top, text="Browse...", command=browse).pack(side=tk.LEFT, padx=4)
    ttk.Label(top, text="Preset:").pack(side=tk.LEFT, padx=(8, 2))
    ttk.Combobox(top, textvariable=preset_var, values=["(none)"] + list(PRESETS.keys()), width=10, state="readonly").pack(side=tk.LEFT)
    ttk.Combobox(top, textvariable=fmt_var, values=["markdown", "xml"], width=10, state="readonly").pack(side=tk.LEFT, padx=4)
    ttk.Checkbutton(top, text="Redact secrets", variable=redact_var).pack(side=tk.LEFT, padx=6)

    # Main split pane
    pane = ttk.PanedWindow(root, orient=tk.HORIZONTAL)
    pane.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 8))

    left_frame = ttk.Frame(pane)
    pane.add(left_frame, weight=1)
    ttk.Label(left_frame, text="Files (check to include):").pack(anchor=tk.W)
    canvas = tk.Canvas(left_frame, bg="#161b22", highlightthickness=1, highlightbackground="#30363d")
    scroll = ttk.Scrollbar(left_frame, orient=tk.VERTICAL, command=canvas.yview)
    checks_frame = tk.Frame(canvas, bg="#161b22")
    checks_frame.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=checks_frame, anchor="nw")
    canvas.configure(yscrollcommand=scroll.set)
    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scroll.pack(side=tk.RIGHT, fill=tk.Y)

    right_frame = ttk.Frame(pane)
    pane.add(right_frame, weight=2)
    ttk.Label(right_frame, text="Live Bundle Preview:").pack(anchor=tk.W)
    preview = tk.Text(
        right_frame,
        bg="#161b22",
        fg="#e6edf3",
        insertbackground="#e6edf3",
        font=("Consolas", 10),
        wrap=tk.NONE,
        relief=tk.FLAT,
    )
    preview.pack(fill=tk.BOTH, expand=True)

    def refresh_preview() -> None:
        selected = {p for p, (var, _) in file_vars.items() if var.get()}
        try:
            preset = None if preset_var.get() == "(none)" else preset_var.get()
            res: PackResult = pack_directory(
                dir_var.get(),
                preset=preset,
                redact=redact_var.get(),
                selected_rel_paths=selected,
            )
            rendered = format_xml(res) if fmt_var.get() == "xml" else format_markdown(res)
            last_rendered["text"] = rendered
            preview.delete("1.0", tk.END)
            preview.insert("1.0", rendered[:60_000] + ("\n... [preview truncated for display]" if len(rendered) > 60_000 else ""))
            status_var.set(
                f"Selected {len(res.included)} file(s) | ~{res.total_tokens:,} estimated tokens (approx.) | {res.total_redactions} redaction(s)"
            )
        except Exception as exc:
            messagebox.showerror("ctxslice error", str(exc))

    def scan_folder() -> None:
        for child in checks_frame.winfo_children():
            child.destroy()
        file_vars.clear()
        try:
            preset = None if preset_var.get() == "(none)" else preset_var.get()
            res = pack_directory(dir_var.get(), preset=preset, redact=redact_var.get())
        except Exception as exc:
            messagebox.showerror("Scan error", str(exc))
            return

        for f in res.included:
            var = tk.BooleanVar(value=True)
            file_vars[f.rel_path] = (var, f.estimated_tokens)
            cb = tk.Checkbutton(
                checks_frame,
                text=f"{f.rel_path} (~{f.estimated_tokens} tok)",
                variable=var,
                command=refresh_preview,
                bg="#161b22",
                fg="#e6edf3",
                selectcolor="#0d1117",
                activebackground="#161b22",
                activeforeground="#58a6ff",
                anchor="w",
            )
            cb.pack(fill=tk.X, padx=4, pady=1)
        refresh_preview()

    # Bottom action bar
    bottom = ttk.Frame(root, padding=10)
    bottom.pack(fill=tk.X)
    ttk.Label(bottom, textvariable=status_var).pack(side=tk.LEFT)

    def copy_bundle() -> None:
        if not last_rendered["text"]:
            return
        root.clipboard_clear()
        root.clipboard_append(last_rendered["text"])
        status_var.set("Copied bundle to clipboard.")

    def export_bundle() -> None:
        if not last_rendered["text"]:
            return
        ext = ".xml" if fmt_var.get() == "xml" else ".md"
        out = filedialog.asksaveasfilename(defaultextension=ext, filetypes=[("Bundle", f"*{ext}"), ("All", "*.*")])
        if out:
            Path(out).write_text(last_rendered["text"], encoding="utf-8")
            status_var.set(f"Exported bundle to {out}")

    ttk.Button(bottom, text="Export...", command=export_bundle).pack(side=tk.RIGHT, padx=4)
    ttk.Button(bottom, text="Copy", command=copy_bundle).pack(side=tk.RIGHT, padx=4)
    ttk.Button(bottom, text="Scan", command=scan_folder).pack(side=tk.RIGHT, padx=4)

    scan_folder()
    root.mainloop()
    return 0
