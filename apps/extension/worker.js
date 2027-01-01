const endpoint = 'http://127.0.0.1:47638/capture';

async function capture(action, tab) {
  try {
    if (!tab) [tab] = await chrome.tabs.query({active: true, lastFocusedWindow: true});
    const [injection] = await chrome.scripting.executeScript({target: {tabId: tab.id}, files: ['probe.js']});
    const video = JSON.parse(injection.result);
    const response = await fetch(endpoint, {
      method: 'POST', redirect: 'error', credentials: 'omit',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify({action, video})
    });
    if (!response.ok) throw new Error('Stack Captions did not accept this video.');
    await chrome.action.setBadgeText({text: ''});
    await chrome.action.setTitle({title: 'Enter a caption range'});
  } catch (error) {
    await chrome.action.setBadgeText({text: '!'});
    await chrome.action.setTitle({title: `Start Stack Captions and open a video tab. ${error.message}`});
  }
}
chrome.commands.onCommand.addListener((action, tab) => capture(action, tab));
chrome.action.onClicked.addListener(tab => capture('range', tab));
