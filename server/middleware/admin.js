const admin = (req, res, next) => {
  if (req.doctor.role !== 'admin') {
    return res.status(403).json({ message: 'Admin only' })
  }
  next()
}

module.exports = admin