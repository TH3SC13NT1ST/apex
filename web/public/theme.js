// Apply the saved theme before first paint, so light mode doesn't flash dark.
try { var t = JSON.parse(localStorage.getItem("apex.theme") || "null"); if (t) document.documentElement.dataset.theme = t; } catch (e) {}
