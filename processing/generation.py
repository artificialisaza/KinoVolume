"""What surrounds a run, for "Generate" and for the queue: its folder and its description."""

import logging
import os

from models import recipe
from models.job import problem
from models.project_state import ProjectState
from models.result import result_mode, sampling_of, tag_result
from models.video_source import VideoSource
from processing import processor_for
from utils import unsaved
from utils.export_metadata import save_export_metadata
from utils.find_video import describe_video
from utils.language import tr

logger = logging.getLogger(__name__)


def reason_against(job):
    """Why *job* can't be done, as a sentence, or an empty text."""
    settings = job.recipe["settings"]
    if (job.mode == "Cuboid" and settings.get("cuboid_fill_mode") == "Fill"
            and settings.get("extraction_mode") == "ai_segment"):
        from processing import object_detector
        if not object_detector.is_onnxruntime_available():
            return tr("Cutting out things by AI needs onnxruntime, which isn't installed.")
        if not object_detector.is_model_available(settings.get("ai_model", "u2netp")):
            return tr("The AI model hasn't been downloaded yet.")
    return problem(job)


def state_for(job):
    """A state of its own for a job.  Raises ValueError if its film can't be used any more."""
    film = job.film
    try:
        video = VideoSource(film.path)
    except ValueError:
        raise ValueError(tr("The film isn't in its place any more.")) from None
    if (video.width, video.height, video.frame_count) != (
            film.width, film.height, film.frame_count):
        video.close()
        raise ValueError(tr("The film has changed since it was put in the queue."))
    state = ProjectState()
    state.set_video_source(video)
    state.current_mode = job.mode
    recipe.put(job.recipe, state)
    marks = job.recipe["range"]
    state.initial_frame, state.last_frame = marks["start"], marks["end"]
    state.sampling_rate = marks["skip"]
    state.include_video_path = job.keep_path
    return state


def prepare(state, folder, wait_to_be_saved, parent=None):
    """The processor for *state*, writing to *folder*, or None if the mode has none.

    With *wait_to_be_saved*, a folder that is made here counts as unsaved.  Raises OSError if
    the folder can't be made.
    """
    make = processor_for(state)
    if make is None:
        return None
    is_new = not os.path.isdir(folder)
    os.makedirs(folder, exist_ok=True)
    if is_new and wait_to_be_saved:
        unsaved.mark(folder)
    processor = make(state, folder, parent=parent)
    processor.remove_empty_folder = is_new
    return processor


def complete(result, state, mode=None, label=""):
    """The result with everything that is known about it, also written into its folder.

    It remembers its own mode and film: every later view and export depends on that and not
    on what the window shows then.
    """
    result = tag_result(result, mode or state.current_mode)
    result["sampling"] = sampling_of(state, result_mode(result))
    result["frame_range"] = f"{state.initial_frame}-{state.last_frame}"
    if label:
        result["label"] = label
    video = state.video_source
    if video is not None:
        result["video_name"] = os.path.splitext(os.path.basename(video.file_path))[0]
        result["source_video"] = describe_video(video)
    folder = result.get("output_dir", "")
    if folder:
        try:
            save_export_metadata(folder, state, result)
        except Exception:  # noqa: BLE001 - the pictures are there and can be used
            logger.exception("Could not save the description of a result")
    return result
