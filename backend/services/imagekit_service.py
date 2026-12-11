from imagekitio import ImageKit

from config import IMAGEKIT_PRIVATE_KEY, IMAGEKIT_URL_ENDPOINT

imagekit = ImageKit(private_key=IMAGEKIT_PRIVATE_KEY)


def upload_file(
    file_bytes: bytes, file_name: str, folder_path: str, content_type: str = "image/png"
) -> str:
    """
    Upload file to imagekit and return CDN URL
    """

    result = imagekit.files.upload(
        file=(file_name, file_bytes, content_type),
        file_name=file_name,
        folder=folder_path,
        is_private_file=False,
        use_unique_file_name=True,
    )
    if result.url is None:
        raise RuntimeError("ImageKit upload did not return a file URL")

    return result.url


def get_variants(base_url: str) -> dict:
    """
    Return 3 sizes variant URLs using imagekit transformations
    """

    return {
        "youtube": f"{base_url}?t=w-1280, h-720, c-maintain_ratio, fo-auto",
        "shorts": f"{base_url}?t=w-1080, h-1920, c-maintain_ratio, fo-auto",
        "square": f"{base_url}?t=w-1080, h-1080, c-maintain_ratio, fo-auto",
    }
