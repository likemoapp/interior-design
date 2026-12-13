import './style.css';
import type {Metadata} from 'next';
export const metadata:Metadata={title:'Atelier Room AI · Design studio',description:'Your local room design workspace'};
export default function Layout({children}:{children:React.ReactNode}){return <html lang="en"><body>{children}</body></html>}
