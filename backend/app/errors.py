"""Every error the API can return: a stable code plus the English text.

The web client translates by code (frontend/src/locales/*.json, keys "error.<code>").
"""

MESSAGES = {
    "bad_url": "A link starting with http:// or https:// is required",
    "host_not_found": "Server {host} was not found",
    "forbidden_address": "This address is not allowed",
    "too_many_redirects": "Too many redirects",
    "server_status": "The server answered with code {status}",
    "fetch_failed": "Could not load data from the link",
    "too_large": "The file is too large (or it is a stream, not a playlist)",
    "timeout": "The server did not answer in time",
    "not_loaded": "Not loaded yet",
    "empty_playlist": "No stations found in the playlist",
    "empty_file": "No stations found in the file",
    "station_not_found": "Station not found",
    "source_not_found": "Source not found",
    "folder_name_required": "Enter a folder name",
    "folder_exists": "A folder with this name already exists",
    "not_folder": "This is not a folder",
    "folder_only_delete": "Single stations can be removed only from a folder",
    "duplicate_stream": "This stream is already in the folder: {name}",
    "cannot_refresh": "This source cannot be refreshed",
    "not_image": "This is not an image",
    "proxy_disabled": "The stream proxy is disabled",
    "not_audio": "This is not an audio stream",
    "length_required": "Content-Length is required",
    "body_too_large": "The request is too large",
    "invalid_request": "Invalid request",
    "csrf": "The X-Tona header is missing",
    "auth_required": "Sign in required",
    "bad_credentials": "Wrong username or password",
    "too_many_attempts": "Too many attempts. Try again in 15 minutes",
    "must_change": "Change your password first",
    "forbidden": "Not enough permissions",
    "wrong_password": "The current password is wrong",
    "same_password": "The new password must be different",
    "user_exists": "This user already exists",
    "user_not_found": "User not found",
    "too_many_sources": "You already have the maximum number of playlists and streams ({limit})",
    "too_many_stations": "Your playlists can hold up to {limit} stations in total",
    "record_unavailable": "Recording is not available on this server",
    "record_overlap": "You already have a recording at this time",
    "record_busy": "The server is busy with other recordings. Try later",
    "record_quota": "Not enough space. Delete old recordings",
    "record_past": "Choose a time from now to 30 days ahead",
    "record_too_many": "Too many planned recordings",
    "recording_not_found": "Recording not found",
    "record_missed": "Missed: the server was not running",
    "record_no_audio": "No sound was received from the station",
    "record_failed": "The recording failed",
    "not_shared": "These favorites are not shared with you",
    "self_change": "You cannot change or delete your own account",
}


class AppError(Exception):
    def __init__(self, code: str, status: int = 400, **params):
        self.code, self.status, self.params = code, status, params
        super().__init__(MESSAGES[code].format(**params))

    def info(self) -> dict:
        return {"code": self.code, "params": self.params}

    def payload(self) -> dict:
        return {"detail": str(self), **self.info()}


class FetchError(AppError):
    """Loading something from the outside world failed."""

    def __init__(self, code: str, **params):
        super().__init__(code, 422, **params)
