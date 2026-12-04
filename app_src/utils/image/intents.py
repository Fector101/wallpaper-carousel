import traceback

from jnius import cast

from utils.logger import app_logger
from utils.platform_compat import LazyJavaClass
from utils.image.image_picker import get_content_resolver

Intent = LazyJavaClass("Intent", "android.content.Intent")

def is_image_uri(uri):
    mime = get_content_resolver().getType(uri)
    return mime and mime.startswith("image/")

def get_uris_when_image_shared_from_another_app(intent)->list:
    tag = "handle_image_sharing_from_others_app"
    if intent is None:
        app_logger.warning(f"{tag}- Intent is None")
        return []
    try:
        action = intent.getAction()

        if action == Intent.ACTION_SEND:
            uri = intent.getParcelableExtra(Intent.EXTRA_STREAM)
            if uri:
                uri = cast("android.net.Uri", uri)
            else:
                uri = intent.getData()
            if not uri or not is_image_uri(uri):
                return []
            image_uris = [uri]
        elif action == Intent.ACTION_SEND_MULTIPLE:
            uris = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM)
            image_uris = [u for u in uris if is_image_uri(u)]
        else:
            return []

        # Clear the intent so it doesn't get reprocessed
        try:
            intent.replaceExtras(None)
        except Exception as error_clearing_intent_extras:
            app_logger.exception(f"Error clearing intent extras: {error_clearing_intent_extras}")
            traceback.print_exc()

        return image_uris

    except Exception as error_handle_image_sharing_from_others_app:
        print(f"error_{tag}", error_handle_image_sharing_from_others_app)
        traceback.print_exc()
        return []
