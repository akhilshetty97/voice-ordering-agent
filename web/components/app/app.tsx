'use client';

import { useMemo } from 'react';
import { TokenSource } from 'livekit-client';
import { useSession } from '@livekit/components-react';
import { WarningIcon } from '@phosphor-icons/react/dist/ssr';
import { AgentSessionProvider } from '@/components/agents-ui/agent-session-provider';
import { StartAudioButton } from '@/components/agents-ui/start-audio-button';
import { CallCard } from '@/components/forno/call-card';
import { MenuBoard } from '@/components/forno/menu-board';
import { Toaster } from '@/components/ui/sonner';
import { useAgentErrors } from '@/hooks/useAgentErrors';
import { useDebugMode } from '@/hooks/useDebug';
import { menu } from '@/lib/forno';

const IN_DEVELOPMENT = process.env.NODE_ENV !== 'production';

function AppSetup() {
  useDebugMode({ enabled: IN_DEVELOPMENT });
  useAgentErrors();

  return null;
}

interface AppProps {
  tokenServerId?: string;
  tokenEndpoint: string;
  agentName?: string;
}

export function App({ tokenServerId, tokenEndpoint, agentName }: AppProps) {
  const tokenSource = useMemo(
    () =>
      tokenServerId
        ? TokenSource.developmentTokenServer(tokenServerId)
        : TokenSource.endpoint(tokenEndpoint),
    [tokenServerId, tokenEndpoint]
  );

  const session = useSession(tokenSource, agentName ? { agentName } : undefined);

  return (
    <AgentSessionProvider session={session}>
      <AppSetup />
      <main className="mx-auto max-w-6xl px-5 pt-10 pb-16 md:px-8">
        <header className="mb-10 border-b pb-6">
          <h1 className="text-primary font-serif text-5xl font-semibold tracking-tight italic">
            {menu.restaurant.name}
          </h1>
          <p className="text-muted-foreground mt-2">{menu.restaurant.tagline}</p>
          <p className="mt-1 text-sm">
            Pickup only · ready in about {menu.restaurant.pickup_minutes} minutes
          </p>
        </header>
        <div className="grid gap-10 lg:grid-cols-[1fr_380px]">
          {/* On a phone the call card comes first, so you can start ordering right away. */}
          <aside className="lg:order-last">
            <div className="lg:sticky lg:top-8">
              <CallCard />
            </div>
          </aside>
          <MenuBoard />
        </div>
        <footer className="text-muted-foreground mt-16 border-t pt-6 text-xs">
          A portfolio demo: Forno Lupo is fictional and no food is cooked. Built with{' '}
          <a
            href="https://docs.livekit.io/agents"
            target="_blank"
            rel="noopener noreferrer"
            className="underline underline-offset-2"
          >
            LiveKit Agents
          </a>
          , Deepgram and Gemini.{' '}
          <a href="/kitchen" className="underline underline-offset-2">
            Kitchen screen
          </a>
        </footer>
      </main>
      <StartAudioButton label="Start Audio" />
      <Toaster
        icons={{
          warning: <WarningIcon weight="bold" />,
        }}
        position="top-center"
        className="toaster group"
        style={
          {
            '--normal-bg': 'var(--popover)',
            '--normal-text': 'var(--popover-foreground)',
            '--normal-border': 'var(--border)',
          } as React.CSSProperties
        }
      />
    </AgentSessionProvider>
  );
}
