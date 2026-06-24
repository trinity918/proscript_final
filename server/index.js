const express = require('express')
const app = express()
require('dotenv').config()
console.log("FRONTEND_ORIGIN =", process.env.FRONTEND_ORIGIN)
const mongoose = require('mongoose')
const port = process.env.PORT || 3000
const cors = require('cors')
const patientRouter = require('./routes/patient.js')
const authRouter = require('./routes/auth.js')
const corsOrigin = process.env.FRONTEND_ORIGIN || '*'
app.use(cors({ origin: corsOrigin, credentials: true }))
app.use(express.static('public'))

app.use(express.json())

app.use(express.urlencoded({ extended: true }))

const required = ['MONGO_URL', 'JWT_SECRET', 'GEMINI_API_KEY']
const missing = required.filter((key) => !process.env[key])
if (missing.length) {
  console.error(`Missing required environment variables: ${missing.join(', ')}`)
  process.exit(1)
}

const MONGO_URL = process.env.MONGO_URL

const PatientHistory = require('./models/PatientHistory.js')

async function seedAIIndex() {
  const aiServiceUrl = process.env.AI_SERVICE_URL || 'http://localhost:8000'
  try {
    const records = await PatientHistory.find({}).limit(500)
    if (records.length === 0) {
      console.log('[seed-index] No patient records found, skipping')
      return
    }
    const payload = records.map((r) => ({
      patient_name: r.name,
      condition: r.diagnosis,
      drugs: r.medication.map((m) => m.medicine).join(','),
      dosage: r.medication.map((m) => m.dosage).join(','),
      age: r.age,
      sex: r.sex,
      allergy: r.allergy || '',
      completed: r.completed || false,
      effectiveness: r.effectiveness || 0,
      side_effects_reported: (r.side_effects || []).join(','),
    }))
    console.log(`[seed-index] Sending ${payload.length} records to AI service...`)
    const resp = await fetch(`${aiServiceUrl}/seed-index`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    const data = await resp.json()
    console.log('[seed-index] AI service response:', data)
  } catch (err) {
    console.warn('[seed-index] Could not seed AI index (AI service may not be running):', err.message)
  }
}

mongoose
  .connect(MONGO_URL)
  .then(() => {
    console.log('connected to db')
    seedAIIndex()
  })
  .catch((err) => console.error(' could not connect to db' + err))

// app.get('/', (req, res) => {
//   res.send('Hello World!')
// })

app.get('/health', (req, res) => {
  res.json({ status: 'ok', service: 'backend' })
})

app.use('/auth', authRouter)
app.use('/', patientRouter)

app.listen(port, () => {
  console.log(`Server listening on port ${port}`)
})
