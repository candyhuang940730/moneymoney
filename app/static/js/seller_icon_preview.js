
document.addEventListener("DOMContentLoaded", () => {
    const categorySelect =
        document.querySelector('select[name="category"]');

    const preview =
        document.querySelector("[data-tech-preview]");

    if (!categorySelect || !preview) return;

    const icons = {
        "電子產品": "ϟ",
        "服飾配件": "◈",
        "生活用品": "⬡",
        "遊戲娛樂": "✦",
        "收藏商品": "◆",
        "其他": "⌁"
    };

    const icon = preview.querySelector("[data-tech-icon]");
    const label = preview.querySelector("[data-tech-label]");

    function updatePreview() {
        const category = categorySelect.value || "其他";

        preview.dataset.category = category;
        icon.textContent = icons[category] || "⌁";
        label.textContent = category;
    }

    categorySelect.addEventListener("change", updatePreview);
    updatePreview();
});
