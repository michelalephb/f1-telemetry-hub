// Supabase Edge Function (Deno): create-checkout. Phase 1 proposal, not deployed.
// The signed in rider asks for a product; we create a Stripe Checkout Session and return its URL.
// Secrets (set with `supabase secrets set`, never in the repo): STRIPE_SECRET_KEY, PRICE_DAY_PASS, PRICE_SEASON, PRICE_COACH, SITE_URL.
import Stripe from 'npm:stripe@^17'
import { createClient } from 'npm:@supabase/supabase-js@^2'

const stripe = new Stripe(Deno.env.get('STRIPE_SECRET_KEY')!)
const PRICES: Record<string, { price: string; mode: 'payment' | 'subscription' }> = {
  day_pass: { price: Deno.env.get('PRICE_DAY_PASS')!, mode: 'payment' },
  season: { price: Deno.env.get('PRICE_SEASON')!, mode: 'subscription' },
  coach: { price: Deno.env.get('PRICE_COACH')!, mode: 'subscription' },
}

Deno.serve(async (req) => {
  const auth = req.headers.get('Authorization') ?? ''
  const supa = createClient(Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_ANON_KEY')!, { global: { headers: { Authorization: auth } } })
  const { data: { user } } = await supa.auth.getUser()
  if (!user) return new Response('Sign in first', { status: 401 })
  const { product, session_id } = await req.json()
  const p = PRICES[product]
  if (!p) return new Response('Unknown product', { status: 400 })
  const site = Deno.env.get('SITE_URL')!
  const checkout = await stripe.checkout.sessions.create({
    mode: p.mode,
    line_items: [{ price: p.price, quantity: 1 }],
    client_reference_id: user.id,
    customer_email: user.email ?? undefined,
    metadata: { rider_id: user.id, product, session_id: session_id ?? '' },
    subscription_data: p.mode === 'subscription' ? { metadata: { rider_id: user.id, product } } : undefined,
    automatic_tax: { enabled: false }, // turn on once Stripe Tax is set up for the states where you sell
    success_url: `${site}/trackday/?paid=1`,
    cancel_url: `${site}/trackday/?paid=0`,
  })
  return Response.json({ url: checkout.url })
})
