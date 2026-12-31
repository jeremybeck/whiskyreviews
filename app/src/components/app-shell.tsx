import type {ReactNode} from 'react';
import {TastingProvider} from './tasting-provider';
// Shared application frame with the approved W5 Discover/Taste stage.
export function AppShell({children}:{children:ReactNode}){return <div className="app-shell"><TastingProvider>{children}</TastingProvider></div>;}
