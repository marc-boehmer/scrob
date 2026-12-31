# app/models/__init__.py
from .base import Base, UserRole, MediaType, CollectionSource
from .users import User, UserSettings, TotpBackupCode
from .connections import MediaServerConnection
from .scrobble_connection import ScrobbleConnection
from .profile import UserProfileData
from .comments import Comment
from .email_activation import EmailActivation
from .password_reset import PasswordResetToken
from .show import Show
from .media import Media
from .collection import Collection, CollectionFile
from .events import WatchEvent
from .ratings import Rating
from .lists import List, ListItem, ListRecommendation
from .sync import SyncJob, SyncStatus
from .library_selections import JellyfinLibrarySelection, EmbyLibrarySelection, PlexLibrarySelection
from .playback_session import PlaybackSession
from .playback_progress import PlaybackProgress
from .follows import Follow
from .friendship import Friendship
from .notification import Notification
from .release_announcement import ReleaseAnnouncement
from .global_settings import GlobalSettings
from .season_override import ShowSeasonOverride
from .media_request import MediaRequest
from .image_cache import ImageCache
from .media_translation import MediaTranslation
from .show_translation import ShowTranslation
from .episode_order import EpisodeOrderMapping, UserShowEpisodeOrder, ShowEpisodePosition
from .rewatch import ShowRewatch, RewatchProgress
from .title_credits import TitleCredits
from .calendar_cache import UserCalendarCache
from .watchlist import WatchlistItem
from .watchlist_alert import WatchlistAlertState
from .rating_reminder import RatingReminder
from .followup_alert import FollowupAlert, FollowupScan
from .person_follow import PersonFollow, PersonMovieState
from .plex_pending_push import PlexPendingPush
from .connection_push_state import ConnectionPushState
from .oauth_device import OAuthDeviceGrant
from .oidc_identity import OidcIdentity
from .saved_filter import SavedFilter
from .web_push import WebPushKey, WebPushSubscription, WebPushDelivery

__all__ = [
    "Base",
    "UserRole", "MediaType", "CollectionSource",
    "User", "UserSettings", "TotpBackupCode",
    "MediaServerConnection",
    "ScrobbleConnection",
    "UserProfileData",
    "Comment",
    "EmailActivation",
    "PasswordResetToken",
    "Show",
    "Media",
    "Collection", "CollectionFile",
    "WatchEvent",
    "Rating",
    "List", "ListItem", "ListRecommendation",
    "SyncJob", "SyncStatus",
    "JellyfinLibrarySelection", "EmbyLibrarySelection", "PlexLibrarySelection",
    "PlaybackSession",
    "PlaybackProgress",
    "Follow",
    "GlobalSettings",
    "ShowSeasonOverride",
    "MediaRequest",
    "ImageCache",
    "MediaTranslation",
    "ShowTranslation",
    "EpisodeOrderMapping", "UserShowEpisodeOrder", "ShowEpisodePosition",
    "ShowRewatch", "RewatchProgress",
    "PlexPendingPush",
    "ConnectionPushState",
    "OAuthDeviceGrant",
    "OidcIdentity",
    "WatchlistItem",
    "WatchlistAlertState",
    "FollowupAlert", "FollowupScan",
    "PersonFollow", "PersonMovieState",
    "ReleaseAnnouncement",
    "SavedFilter",
    "WebPushKey", "WebPushSubscription", "WebPushDelivery",
]
