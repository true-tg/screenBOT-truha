import base64
import html
import logging
import os
from typing import Optional

from playwright.async_api import Browser, Playwright, async_playwright

logger = logging.getLogger("CardGenerator")


class CardGenerator:
    """Рендерить HTML-шаблон картки у високоякісний PNG за допомогою Playwright."""

    def __init__(self, template_path: str = "template.html", logo_path: str = "assets/logo.png"):
        self.template_path = template_path
        self.logo_path = logo_path
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._template_html: str = ""
        self._logo_data_uri: str = ""

    async def start(self) -> None:
        """Запускає екземпляр Chromium та кешує шаблон і логотип."""
        if not os.path.exists(self.template_path):
            raise FileNotFoundError(f"Шаблон не знайдено: {self.template_path}")

        with open(self.template_path, "r", encoding="utf-8") as f:
            self._template_html = f.read()

        # Завантажуємо логотип з assets/, якщо файл існує
        if os.path.exists(self.logo_path):
            with open(self.logo_path, "rb") as f:
                b64_logo = base64.b64encode(f.read()).decode("utf-8")
                self._logo_data_uri = f"data:image/png;base64,{b64_logo}"
        else:
            logger.warning(
                f"Файл логотипу {self.logo_path} не знайдено. Буде використано SVG-логотип за замовчуванням."
            )
            self._logo_data_uri = ""

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
            ],
        )
        logger.info("Chromium успішно запущено.")

    async def stop(self) -> None:
        """Коректно закриває браузер і Playwright."""
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    @staticmethod
    def _calculate_font_size(text: str, aspect_ratio: str) -> int:
        """Автоматично підбирає розмір шрифту залежно від довжини тексту."""
        length = len(text.strip())
        if aspect_ratio == "1:1":
            if length < 120:
                return 34
            elif length < 260:
                return 28
            elif length < 450:
                return 24
            else:
                return 21
        else:
            # Для "4:5" та "auto"
            if length < 140:
                return 36
            elif length < 280:
                return 31
            elif length < 520:
                return 27
            elif length < 850:
                return 24
            else:
                return 22

    @staticmethod
    def _format_paragraphs(text: str, highlight_first: bool = False) -> str:
        """Безпечно екранує HTML та перетворює переноси рядків у чисті абзаци."""
        safe_text = html.escape(text.strip())
        paragraphs = safe_text.split("\n")
        html_parts = []
        first_non_empty_done = False

        for line in paragraphs:
            stripped = line.strip()
            if not stripped:
                html_parts.append('<div class="spacer"></div>')
                continue

            if highlight_first and not first_non_empty_done:
                html_parts.append(f'<p class="lead">{stripped}</p>')
                first_non_empty_done = True
            else:
                html_parts.append(f"<p>{stripped}</p>")

        return "\n".join(html_parts)

    async def render_card(
        self,
        source_name: str,
        text: str,
        is_verified: bool = False,
        avatar_bytes: Optional[bytes] = None,
        source_tag: Optional[str] = None,
        aspect_ratio: str = "auto",
        highlight_first: bool = False,
    ) -> bytes:
        """Генерує PNG-зображення картки та повертає його як байти."""
        if not self._browser:
            await self.start()

        # Підготовка аватарки або заглушки з першою літерою
        if avatar_bytes:
            b64_avatar = base64.b64encode(avatar_bytes).decode("utf-8")
            avatar_html = f'<img src="data:image/jpeg;base64,{b64_avatar}" alt="avatar" class="avatar-img" />'
        else:
            initial = html.escape(source_name.strip()[0].upper()) if source_name.strip() else "Т"
            avatar_html = f'<div class="avatar-fallback">{initial}</div>'

        # Іконка синьої галочки верифікації
        verified_html = ""
        if is_verified:
            verified_html = (
                '<svg class="verified-icon" viewBox="0 0 24 24" fill="none" '
                'xmlns="http://www.w3.org/2000/svg">'
                '<circle cx="12" cy="12" r="10" fill="#0095F6"/>'
                '<path d="M10.2 15.6L6.7 12.1L8.1 10.7L10.2 12.8L15.9 7.1L17.3 8.5L10.2 15.6Z" '
                'fill="white"/></svg>'
            )

        # Логотип справа (з файлу Trueha_Logo_Color (2).png або векторний fallback)
        if self._logo_data_uri:
            logo_html = f'<img src="{self._logo_data_uri}" alt="ТР ХА" class="brand-logo-img" />'
        else:
            logo_html = """
            <div class="brand-logo-svg">
                <span class="logo-text">ТР</span>
                <svg class="logo-bolt" viewBox="0 0 32 48" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M19.5 2L4 27H16L12.5 46L28 21H16L19.5 2Z" fill="#FFD400"/>
                </svg>
                <span class="logo-text">ХА</span>
            </div>
            """

        font_size = self._calculate_font_size(text, aspect_ratio)
        formatted_body = self._format_paragraphs(text, highlight_first=highlight_first)
        footer_text = html.escape(source_tag if source_tag else source_name)

        # Визначаємо розміри полотна (базова ширина 1080px для високої чіткості)
        width = 1080
        height_style = "auto"
        min_height = 1080
        if aspect_ratio == "1:1":
            min_height = 1080
            height_style = "1080px"
        elif aspect_ratio == "4:5":
            min_height = 1350
            height_style = "1350px"

        rendered_html = (
            self._template_html
            .replace("{{WIDTH}}", str(width))
            .replace("{{MIN_HEIGHT}}", str(min_height))
            .replace("{{HEIGHT_STYLE}}", height_style)
            .replace("{{AVATAR_HTML}}", avatar_html)
            .replace("{{SOURCE_NAME}}", html.escape(source_name))
            .replace("{{VERIFIED_HTML}}", verified_html)
            .replace("{{LOGO_HTML}}", logo_html)
            .replace("{{FONT_SIZE}}", str(font_size))
            .replace("{{BODY_HTML}}", formatted_body)
            .replace("{{FOOTER_TEXT}}", footer_text)
        )

        page = await self._browser.new_page(
            viewport={"width": width, "height": min_height},
            device_scale_factor=2,  # Retina / 2x чіткість
        )
        try:
            await page.set_content(rendered_html, wait_until="networkidle")
            # Чекаємо завантаження шрифтів
            await page.evaluate("() => document.fonts.ready")
            card_element = await page.query_selector("#capture")
            png_bytes = await card_element.screenshot(type="png")
            return png_bytes
        finally:
            await page.close()
