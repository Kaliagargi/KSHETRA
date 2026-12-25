"""Every expected failure has a name. The API turns these into answers; nothing else does."""

from __future__ import annotations


class KshetraError(Exception):
    """`code` is stable and is what the website translates. `title` is for developers."""

    code = "error"
    title = "Something went wrong"
    status = 500


class NotLoggedIn(KshetraError):
    code, title, status = "not_logged_in", "Please log in", 401


class CsrfFailed(KshetraError):
    code, title, status = "csrf_failed", "The page is out of date; reload it", 403


class NotFound(KshetraError):
    """Also used when the item belongs to someone else, so nobody can test which IDs exist."""

    code, title, status = "not_found", "Not found", 404


class BoundaryInvalid(KshetraError):
    code, title, status = "boundary_invalid", "The field boundary is not a valid shape", 422


class BoundaryOutsideIndia(KshetraError):
    code, title, status = "boundary_outside_india", "The field is outside India", 422


class AreaOutOfRange(KshetraError):
    code, title, status = "area_out_of_range", "The field must be 0.05 to 100 hectares", 422


class CropNameInvalid(KshetraError):
    code, title, status = "crop_name_invalid", "The crop name is not valid", 422


class CropValuesInvalid(KshetraError):
    code, title, status = "crop_values_invalid", "A crop value is missing or impossible", 422


class DateInvalid(KshetraError):
    code, title, status = "date_invalid", "The date is not possible here", 422


class SampleInvalid(KshetraError):
    code, title, status = "sample_invalid", "The sample does not fit this field", 422


class KeyReused(KshetraError):
    code, title, status = "key_reused", "This request key was used for something else", 422


class TooManyRequests(KshetraError):
    code, title, status = "too_many_requests", "Daily limit reached", 429


class AlreadyRunning(KshetraError):
    code, title, status = "already_running", "A prediction is already running", 409


class OutOfDate(KshetraError):
    code, title, status = "out_of_date", "Someone changed this first; reload it", 409


class NameTaken(KshetraError):
    code, title, status = "name_taken", "This username is taken", 409


class LastAdmin(KshetraError):
    code, title, status = "last_admin", "The last admin cannot be disabled", 409


class StartingUp(KshetraError):
    code, title, status = "starting_up", "Starting up; try again in 3 seconds", 503


class SourceDown(KshetraError):
    """An outside service failed or is paused. Used by the worker."""

    code, title, status = "source_down", "A data source is not answering", 503


class NoWeather(KshetraError):
    code, title, status = "no_weather", "Not enough weather data for this field", 503


class ModelRefused(KshetraError):
    code, title, status = "model_refused", "The model files did not pass their checks", 500
