import type {ReactNode} from 'react';
// Shared application frame. Navigation arrives only with an authorized later stage.
export function AppShell({children}:{children:ReactNode}){return <div className="app-shell">{children}</div>;}
