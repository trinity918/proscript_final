const Doctor = require('../models/DoctorSchema')
const bcrypt = require('bcryptjs')
const jwt = require('jsonwebtoken')

const registerDoctor = async (req, res) => {
  const { name, age, email, password, hospital_id } = req.body

  try {
    const existingDoctor = await Doctor.findOne({ email_id: email })
    if (existingDoctor) {
      return res.status(400).json({ message: 'Doctor already exists' })
    }

    const hashedPassword = await bcrypt.hash(password, 10)

    const newDoctor = new Doctor({
      name,
      age,
      email_id: email,
      password: hashedPassword,
      Hospital: hospital_id,
    })

    await newDoctor.save()

    const token = jwt.sign(
      {
        doctorId: newDoctor._id,
        email: newDoctor.email_id,
        role: newDoctor.role,
      },
      process.env.JWT_SECRET,
      { expiresIn: '7d' }
    )

    const doctorResponse = {
      _id: newDoctor._id,
      name: newDoctor.name,
      age: newDoctor.age,
      email_id: newDoctor.email_id,
      role: newDoctor.role,
      Hospital: newDoctor.Hospital,
    }

    res.status(201).json({
      token,
      doctor: doctorResponse,
    })
  } catch (err) {
    console.error(err)
    res.status(500).json({ message: 'Server error' })
  }
}

const loginDoctor = async (req, res) => {
  const { email, password } = req.body

  try {
    const doctor = await Doctor.findOne({ email_id: email })
    if (!doctor) {
      return res.status(400).json({ message: 'Invalid credentials' })
    }

    const isMatch = await bcrypt.compare(password, doctor.password)
    if (!isMatch) {
      return res.status(400).json({ message: 'Invalid credentials' })
    }

    const token = jwt.sign(
      {
        doctorId: doctor._id,
        email: doctor.email_id,
        role: doctor.role,
      },
      process.env.JWT_SECRET,
      { expiresIn: '7d' }
    )

    const doctorResponse = {
      _id: doctor._id,
      name: doctor.name,
      age: doctor.age,
      email_id: doctor.email_id,
      role: doctor.role,
      Hospital: doctor.Hospital,
    }

    res.status(200).json({
      token,
      doctor: doctorResponse,
    })
  } catch (err) {
    console.error(err)
    res.status(500).json({ message: 'Server error' })
  }
}

const getCurrentDoctor = async (req, res) => {
  try {
    const doctor = await Doctor.findById(req.doctor.doctorId).select('-password')
    if (!doctor) {
      return res.status(404).json({ message: 'Doctor not found' })
    }
    res.status(200).json({ doctor })
  } catch (err) {
    console.error(err)
    res.status(500).json({ message: 'Server error' })
  }
}

module.exports = {
  registerDoctor,
  loginDoctor,
  getCurrentDoctor,
}