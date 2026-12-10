import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { Toaster } from 'sonner'
import './index.css'
import App from './App'
import { RobotProvider } from '@/hooks/robot'
import { ThemeProvider, useTheme } from '@/hooks/theme'
import { SidebarProvider } from '@/hooks/sidebar'
import { TooltipProvider } from '@/components/ui/tooltip'

function Themed() {
  const { theme } = useTheme()
  return (
    <>
      <App />
      <Toaster theme={theme} position="bottom-right" richColors closeButton />
    </>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
      <TooltipProvider>
        <BrowserRouter>
          <RobotProvider>
            <SidebarProvider>
              <Themed />
            </SidebarProvider>
          </RobotProvider>
        </BrowserRouter>
      </TooltipProvider>
    </ThemeProvider>
  </StrictMode>,
)
