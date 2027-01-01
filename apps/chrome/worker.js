async function invoke(action, tab) {
  if (!tab) [tab] = await chrome.tabs.query({active: true, lastFocusedWindow: true});
  if (!tab?.id) return;
  const tabId = tab.id;
  try {
    const target = {tabId};
    await chrome.scripting.executeScript({target, files: ['stack.js']});
    await chrome.scripting.executeScript({target, func: a => globalThis.stackCaptions(a), args: [action]});
    await chrome.action.setBadgeText({tabId, text: ''});
    await chrome.action.setTitle({tabId, title: 'Stack Captions · Enter a range'});
  } catch {
    await chrome.action.setBadgeText({tabId, text: '!'});
    await chrome.action.setTitle({tabId, title: 'Open a regular website video tab first.'});
  }
}
chrome.commands.onCommand.addListener(invoke);
chrome.action.onClicked.addListener(tab => invoke('range', tab));
