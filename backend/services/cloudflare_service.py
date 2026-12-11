import base64
from io import BytesIO

import httpx
from PIL import Image

from config import CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN  # pyright: ignore[reportAttributeAccessIssue]

MODEL_ID = "@cf/black-forest-labs/flux-2-klein-9b"
CLOUDFLARE_API_URL = (
    f"https://api.cloudflare.com/client/v4/accounts/"
    f"{CLOUDFLARE_ACCOUNT_ID}/ai/run/{MODEL_ID}"
)


def _prepare_reference_image(raw_bytes: bytes) -> bytes:
    """Resize headshot to fit within 512x512 (Cloudflare requirement) and encode as PNG."""
    with Image.open(BytesIO(raw_bytes)) as img:
        img = img.convert("RGB")
        img.thumbnail((512, 512), Image.Resampling.LANCZOS)
        output = BytesIO()
        img.save(output, format="PNG")
        return output.getvalue()


async def generate_thumbnail(
    prompt: str, style_prompt: str, headshot_url: str
) -> bytes:
    """
    Use Cloudflare Workers AI with FLUX.2 [klein] 9B.
    Download and resize the headshot URL, pass it as input_image_0,
    and return RAW PNG bytes.
    """
    full_prompt = (
        f"{style_prompt}\n\n"
        f"User request: {prompt}\n\n"
        "IMPORTANT: The generated thumbnail MUST prominently feature the person "
        "shown in the provided reference headshot photo (image 0). Keep their likeness accurate."
    )

    async with httpx.AsyncClient(timeout=90.0) as client:
        # 1. Fetch and prepare the reference headshot
        img_resp = await client.get(headshot_url)
        img_resp.raise_for_status()
        prepared_headshot = _prepare_reference_image(img_resp.content)

        # 2. Send multipart/form-data request to Cloudflare Workers AI
        response = await client.post(
            CLOUDFLARE_API_URL,
            headers={"Authorization": f"Bearer {CLOUDFLARE_API_TOKEN}"},
            data={
                "prompt": full_prompt,
                "width": "1536",
                "height": "1024",
            },
            files={
                "input_image_0": ("headshot.png", prepared_headshot, "image/png"),
            },
        )
        response.raise_for_status()

        # 3. Decode the base64 image from Cloudflare's JSON envelope and ensure PNG bytes
        payload = response.json()
        if not payload.get("success", True):
            raise RuntimeError(f"Cloudflare API error: {payload.get('errors')}")

        b64_image = payload.get("result", {}).get("image")
        if not b64_image:
            raise RuntimeError("No image generation in the response")

        raw_output_bytes = base64.b64decode(b64_image)

        # Convert output to guaranteed PNG bytes (Cloudflare often returns JPEG)
        with Image.open(BytesIO(raw_output_bytes)) as out_img:
            png_buffer = BytesIO()
            out_img.save(png_buffer, format="PNG")
            return png_buffer.getvalue()
