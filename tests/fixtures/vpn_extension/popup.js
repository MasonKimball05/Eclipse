window.connect = (value) => chrome.runtime.sendMessage({ connect: value }).then((said) => { window.said = said; });
