# 024: Results you keep, and one place for captures

## Why

Every generation leaves a folder, also the ten that were only tries. Captures land in the
output folder for some modes and inside the result for others. Only one result can be open:
to see the one before, its folder has to be found again.

## Decisions

- A result is written to its final place at once. A small file `.not-saved` in the folder
  says that nobody decided to keep it. Saving removes that file, so nothing is moved, no path
  changes and a crash loses nothing: the next start finds such folders again.
- All results of the session are in one list, beside the preview buttons. Several are open at
  once in that sense: one click shows another, with its saved or unsaved state.
- The question comes when the window closes (default), before each new generation, or never
  ("Save every one", as it was). What isn't kept goes to the Trash, never away for good.
- Exporting a view or a PDF into a result's folder is a decision: it saves the result.
- Only folders that the app made for one result can be unsaved. Without "Auto-name
  subfolder" everything goes to the chosen folder and is saved, as before.
- Captures, recordings and rendered videos go to `Captures` in the output folder, for every
  mode, named after the film and the mode.

## Steps

1. `utils/unsaved.py`: mark, unmark, find those of a process that no longer runs, size, move
   to the Trash. **Verify:** a folder without the mark can't be thrown away by it.
2. `models/result_shelf.py`: the list, saving, renaming, throwing away.
   **Verify:** renaming keeps all paths of the result valid; a running export blocks it.
3. `utils/captures.py`: one function for the name of a capture; used by the 2D view, the 3D
   view, recordings and rendered videos. **Verify:** every kind of result gives the same folder.
4. `ui/results_list.py`: the button with the list, the button "Save result", the dialog.
   **Verify:** the words on the dialog's button say what will happen ("Save 2, delete 1").
5. Main window: mark before generating, remove what a cancelled run left, ask on closing and,
   if chosen, before the next one; ask too when unsaved results fill the disk.
   **Verify:** cancel keeps the window and all results.
6. README and CLINE_MEMORY.

## Do not

- Delete a folder that has no mark, or that another window of the app is using.
- Ask twice about the same results.
