/**
 * Seed script: inserts 10 realistic PatientHistory records for development/demo.
 *
 * Usage:
 *   cd server
 *   node scripts/seedPatients.js
 *
 * Safe to run multiple times — uses unique emails to skip duplicates.
 */
const mongoose = require('mongoose')
require('dotenv').config({ path: require('path').resolve(__dirname, '..', '.env') })

const PatientHistory = require('../models/PatientHistory.js')
const Doctor = require('../models/DoctorSchema.js')

const records = [
  {
    name: 'Rajesh Kumar',
    age: 58,
    sex: 'male',
    patient_email: 'rajesh.kumar.seed@example.com',
    patient_phone: '9876543210',
    symptoms: ['headache', 'dizziness', 'blurred vision'],
    diagnosis: 'Hypertension',
    medication: [
      { medicine: 'amlodipine', dosage: 5, frequency: 1 },
      { medicine: 'losartan', dosage: 50, frequency: 1 },
    ],
    medication_start_date: new Date('2026-01-10'),
    medication_end_date: new Date('2026-04-10'),
    notes: 'BP at presentation 160/100. Target below 140/90.',
    side_effects: ['ankle swelling'],
    completed: true,
    effectiveness: 8,
    allergy: [],
    pregnant: false,
  },
  {
    name: 'Priya Sharma',
    age: 45,
    sex: 'female',
    patient_email: 'priya.sharma.seed@example.com',
    patient_phone: '9876543211',
    symptoms: ['frequent urination', 'fatigue', 'increased thirst'],
    diagnosis: 'Type 2 Diabetes',
    medication: [
      { medicine: 'metformin', dosage: 500, frequency: 2 },
      { medicine: 'glimepiride', dosage: 2, frequency: 1 },
    ],
    medication_start_date: new Date('2025-11-15'),
    medication_end_date: new Date('2026-05-15'),
    notes: 'HbA1c 8.2% at diagnosis. Dietary counseling provided.',
    side_effects: ['nausea', 'mild diarrhea'],
    completed: true,
    effectiveness: 7,
    allergy: ['sulfa'],
    pregnant: false,
  },
  {
    name: 'Arjun Mehta',
    age: 19,
    sex: 'male',
    patient_email: 'arjun.mehta.seed@example.com',
    patient_phone: '9876543212',
    symptoms: ['papules', 'pustules', 'oily skin'],
    diagnosis: 'Acne Vulgaris',
    medication: [
      { medicine: 'doxycycline', dosage: 100, frequency: 2 },
      { medicine: 'adapalene', dosage: 1, frequency: 1 },
    ],
    medication_start_date: new Date('2026-02-01'),
    medication_end_date: new Date('2026-05-01'),
    notes: 'Moderate inflammatory acne on face and back.',
    side_effects: ['photosensitivity', 'dry skin'],
    completed: true,
    effectiveness: 6,
    allergy: [],
    pregnant: false,
  },
  {
    name: 'Sneha Reddy',
    age: 28,
    sex: 'female',
    patient_email: 'sneha.reddy.seed@example.com',
    patient_phone: '9876543213',
    symptoms: ['wheezing', 'shortness of breath', 'chest tightness'],
    diagnosis: 'Asthma',
    medication: [
      { medicine: 'salbutamol', dosage: 100, frequency: 3 },
      { medicine: 'budesonide', dosage: 200, frequency: 2 },
    ],
    medication_start_date: new Date('2026-03-05'),
    medication_end_date: new Date('2026-06-05'),
    notes: 'Moderate persistent asthma. Peak flow 65% predicted.',
    side_effects: ['oral thrush', 'tremor'],
    completed: true,
    effectiveness: 9,
    allergy: ['aspirin'],
    pregnant: false,
  },
  {
    name: 'Vikram Patel',
    age: 35,
    sex: 'male',
    patient_email: 'vikram.patel.seed@example.com',
    patient_phone: '9876543214',
    symptoms: ['throbbing headache', 'nausea', 'light sensitivity'],
    diagnosis: 'Migraine',
    medication: [
      { medicine: 'sumatriptan', dosage: 50, frequency: 1 },
      { medicine: 'propranolol', dosage: 40, frequency: 2 },
    ],
    medication_start_date: new Date('2026-01-20'),
    medication_end_date: new Date('2026-04-20'),
    notes: 'Episodic migraine without aura, 4-5 attacks per month.',
    side_effects: ['drowsiness'],
    completed: true,
    effectiveness: 7,
    allergy: [],
    pregnant: false,
  },
  {
    name: 'Ananya Iyer',
    age: 52,
    sex: 'female',
    patient_email: 'ananya.iyer.seed@example.com',
    patient_phone: '9876543215',
    symptoms: ['no symptoms', 'elevated cholesterol on labs'],
    diagnosis: 'Hyperlipidemia',
    medication: [
      { medicine: 'atorvastatin', dosage: 20, frequency: 1 },
    ],
    medication_start_date: new Date('2025-12-01'),
    medication_end_date: new Date('2026-06-01'),
    notes: 'LDL 185 mg/dL, total cholesterol 260. Statin initiated.',
    side_effects: ['muscle aches'],
    completed: true,
    effectiveness: 8,
    allergy: ['penicillin'],
    pregnant: false,
  },
  {
    name: 'Meera Nair',
    age: 31,
    sex: 'female',
    patient_email: 'meera.nair.seed@example.com',
    patient_phone: '9876543216',
    symptoms: ['fatigue', 'pallor', 'brittle nails', 'pica'],
    diagnosis: 'Iron Deficiency Anemia',
    medication: [
      { medicine: 'ferrous sulfate', dosage: 65, frequency: 3 },
      { medicine: 'vitamin c', dosage: 250, frequency: 1 },
    ],
    medication_start_date: new Date('2026-02-15'),
    medication_end_date: new Date('2026-05-15'),
    notes: 'Hemoglobin 8.4 g/dL, ferritin 6 ng/mL. Heavy menstrual bleeding identified as cause.',
    side_effects: ['constipation', 'dark stools'],
    completed: true,
    effectiveness: 7,
    allergy: [],
    pregnant: false,
  },
  {
    name: 'Aditya Joshi',
    age: 24,
    sex: 'male',
    patient_email: 'aditya.joshi.seed@example.com',
    patient_phone: '9876543217',
    symptoms: ['sore throat', 'cough', 'runny nose', 'low-grade fever'],
    diagnosis: 'Upper Respiratory Infection',
    medication: [
      { medicine: 'amoxicillin', dosage: 500, frequency: 3 },
      { medicine: 'cetirizine', dosage: 10, frequency: 1 },
    ],
    medication_start_date: new Date('2026-04-10'),
    medication_end_date: new Date('2026-04-20'),
    notes: 'Pharyngeal erythema, no exudate. Rapid strep negative.',
    side_effects: ['mild stomach upset'],
    completed: true,
    effectiveness: 8,
    allergy: [],
    pregnant: false,
  },
  {
    name: 'Kavita Deshmukh',
    age: 42,
    sex: 'female',
    patient_email: 'kavita.deshmukh.seed@example.com',
    patient_phone: '9876543218',
    symptoms: ['weight gain', 'cold intolerance', 'dry skin', 'constipation'],
    diagnosis: 'Hypothyroidism',
    medication: [
      { medicine: 'levothyroxine', dosage: 50, frequency: 1 },
    ],
    medication_start_date: new Date('2025-10-01'),
    medication_end_date: new Date('2026-04-01'),
    notes: 'TSH 12.8 mIU/L, free T4 0.6 ng/dL. Autoimmune thyroiditis suspected.',
    side_effects: [],
    completed: true,
    effectiveness: 9,
    allergy: [],
    pregnant: false,
  },
  {
    name: 'Rohan Gupta',
    age: 62,
    sex: 'male',
    patient_email: 'rohan.gupta.seed@example.com',
    patient_phone: '9876543219',
    symptoms: ['chest pain on exertion', 'swollen ankles', 'shortness of breath'],
    diagnosis: 'Hypertension',
    medication: [
      { medicine: 'lisinopril', dosage: 10, frequency: 1 },
      { medicine: 'hydrochlorothiazide', dosage: 25, frequency: 1 },
      { medicine: 'aspirin', dosage: 75, frequency: 1 },
    ],
    medication_start_date: new Date('2025-09-15'),
    medication_end_date: new Date('2026-03-15'),
    notes: 'Stage 2 hypertension with LVH on ECG. Cardiovascular risk assessment high.',
    side_effects: ['dry cough', 'frequent urination'],
    completed: true,
    effectiveness: 7,
    allergy: ['ibuprofen'],
    pregnant: false,
  },
]

async function seed() {
  try {
    await mongoose.connect(process.env.MONGO_URL)
    console.log('Connected to MongoDB')

    // Assign records to existing doctors (round-robin)
    const doctors = await Doctor.find({}).lean()
    if (doctors.length === 0) {
      console.error('No doctors found. Register at least one doctor first.')
      process.exit(1)
    }
    console.log(`Found ${doctors.length} doctor(s): ${doctors.map(d => d.name).join(', ')}`)

    let inserted = 0
    let skipped = 0

    for (let i = 0; i < records.length; i++) {
      const rec = records[i]
      const existing = await PatientHistory.findOne({ patient_email: rec.patient_email })
      if (existing) {
        console.log(`  Skipping ${rec.name} (${rec.patient_email}) — already exists`)
        skipped++
        continue
      }

      rec.doctor = doctors[i % doctors.length]._id
      await PatientHistory.create(rec)
      console.log(`  Inserted: ${rec.name} | ${rec.diagnosis} | doctor: ${doctors[i % doctors.length].name}`)
      inserted++
    }

    console.log('')
    console.log('=== Seed Results ===')
    console.log(`Inserted: ${inserted}`)
    console.log(`Skipped (duplicate email): ${skipped}`)

    const total = await PatientHistory.countDocuments({})
    const completed = await PatientHistory.countDocuments({ completed: true })
    console.log(`Total PatientHistory documents: ${total}`)
    console.log(`Completed documents: ${completed}`)
  } catch (err) {
    console.error('Seed error:', err.message)
    process.exit(1)
  } finally {
    await mongoose.disconnect()
    console.log('Disconnected from MongoDB')
  }
}

seed()
