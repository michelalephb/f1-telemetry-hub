// Supabase Edge Function (Deno): stripe-webhook. Phase 1 proposal, not deployed.
// Stripe calls this after payments. It is the ONLY writer of entitlements, using the service role key.
// Deploy with JWT verification off for this one function (Stripe does not send a Supabase JWT); the Stripe
// signature check below is what authenticates the call. Secrets: STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET.
import Stripe from 'npm:stripe@^17'
import { createClient } from 'npm:@supabase/supabase-js@^2'

const stripe = new Stripe(Deno.env.get('STRIPE_SECRET_KEY')!)
const admin = createClient(Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!)

Deno.serve(async (req) => {
  const sig = req.headers.get('stripe-signature') ?? ''
  const body = await req.text()
  let event: Stripe.Event
  try {
    event = await stripe.webhooks.constructEventAsync(body, sig, Deno.env.get('STRIPE_WEBHOOK_SECRET')!)
  } catch {
    return new Response('Bad signature', { status: 400 })
  }

  if (event.type === 'checkout.session.completed') {
    const s = event.data.object as Stripe.Checkout.Session
    const rider = s.client_reference_id
    const product = s.metadata?.product
    if (rider && product) {
      await admin.from('riders').upsert({ id: rider, stripe_customer_id: typeof s.customer === 'string' ? s.customer : null })
      const until = product === 'day_pass' ? new Date(Date.now() + 7 * 86400e3).toISOString() : null // a day pass covers one event, with a week to upload
      await admin.from('entitlements').insert({ rider_id: rider, kind: product, stripe_ref: (s.subscription as string) ?? s.id, valid_until: until })
    }
  }
  if (event.type === 'customer.subscription.deleted' || event.type === 'customer.subscription.updated') {
    const sub = event.data.object as Stripe.Subscription
    const active = sub.status === 'active' || sub.status === 'trialing'
    await admin.from('entitlements').update({ status: active ? 'active' : 'cancelled' }).eq('stripe_ref', sub.id)
  }
  if (event.type === 'charge.refunded') {
    const ch = event.data.object as Stripe.Charge
    if (typeof ch.payment_intent === 'string') {
      const list = await stripe.checkout.sessions.list({ payment_intent: ch.payment_intent, limit: 1 })
      const cs = list.data[0]
      if (cs) await admin.from('entitlements').update({ status: 'refunded' }).eq('stripe_ref', cs.id)
    }
  }
  return new Response('ok')
})
