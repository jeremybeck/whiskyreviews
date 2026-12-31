export const THEME_KEY='drammerly:device-theme';
export type DeviceTheme='system'|'light'|'dark';
export const deviceTheme=(value:unknown):DeviceTheme=>value==='light'||value==='dark'?value:'system';
// A parser-blocking head script applies the palette before body paint, even without hydration.
// Fixed source only; no member input is interpolated into executable text.
export const THEME_BOOT=`(function(){var key='drammerly:device-theme',media=matchMedia('(prefers-color-scheme: dark)'),choice='system';function read(){try{var v=localStorage.getItem(key);choice=v==='light'||v==='dark'?v:'system'}catch(e){choice='system'}}function apply(){var root=document.documentElement,dark=choice==='dark'||choice==='system'&&media.matches;root.classList.toggle('dark',dark);root.classList.toggle('light',!dark);root.dataset.theme=choice}addEventListener('drammerly:theme',function(e){choice=e.detail;apply()});read();apply();media.addEventListener('change',apply);addEventListener('storage',function(e){if(e.key===key||e.key===null){read();apply()}})})();`;
export function applyDeviceTheme(choice:DeviceTheme){
 const root=document.documentElement,dark=choice==='dark'||choice==='system'&&matchMedia('(prefers-color-scheme: dark)').matches;
 // The head listener rereads storage on System changes; same-document choices also notify it.
 try{localStorage.setItem(THEME_KEY,choice);}catch{}
 root.classList.toggle('dark',dark);root.classList.toggle('light',!dark);root.dataset.theme=choice;
 window.dispatchEvent(new CustomEvent('drammerly:theme',{detail:choice}));
}
