"""Cities to collect after the first 100: district headquarters and other large towns
(roughly 1 lakh+ people) across every state, plus popular wedding and event
destinations. Hand-picked so the list is spread across India instead of following
OpenStreetMap's mapping density, which over-represents small towns in a few states.
Names that the place resolver cannot place are skipped by the collector."""

MORE_CITIES = [
    # Punjab, Haryana, Himachal, J&K, Uttarakhand
    "Hoshiarpur", "Pathankot", "Moga", "Firozpur", "Batala", "Abohar", "Kapurthala", "Sangrur", "Barnala", "Rajpura",
    "Khanna", "Phagwara", "Muktsar", "Fazilka", "Mansa", "Faridkot", "Ambala", "Karnal", "Panipat", "Sonipat",
    "Rohtak", "Hisar", "Sirsa", "Bhiwani", "Yamunanagar", "Kurukshetra", "Kaithal", "Rewari", "Jind", "Palwal",
    "Solan", "Mandi", "Dharamshala", "Manali", "Kullu", "Jammu", "Srinagar", "Katra", "Haridwar", "Haldwani",
    "Roorkee", "Rudrapur", "Kashipur", "Nainital",
    # Uttar Pradesh, Bihar, Jharkhand
    "Ayodhya", "Mathura", "Vrindavan", "Aligarh", "Jhansi", "Gorakhpur", "Bareilly", "Moradabad", "Saharanpur",
    "Muzaffarnagar", "Shahjahanpur", "Rampur", "Etawah", "Mainpuri", "Sitapur", "Hardoi", "Unnao", "Rae Bareli",
    "Sultanpur", "Faizabad", "Basti", "Deoria", "Azamgarh", "Jaunpur", "Mirzapur", "Ballia", "Hapur", "Bulandshahr",
    "Noida", "Greater Noida", "Ghaziabad", "Bhagalpur", "Muzaffarpur", "Darbhanga", "Gaya", "Purnia", "Begusarai",
    "Arrah", "Bodh Gaya", "Hazaribagh", "Deoghar", "Giridih", "Bokaro",
    # Rajasthan, Gujarat, Madhya Pradesh, Chhattisgarh
    "Bikaner", "Ajmer", "Alwar", "Bhilwara", "Sikar", "Pali", "Sri Ganganagar", "Bharatpur", "Chittorgarh",
    "Jaisalmer", "Mount Abu", "Sawai Madhopur", "Neemrana", "Kutch", "Bhuj", "Gandhidham", "Anand", "Nadiad",
    "Navsari", "Valsad", "Vapi", "Bharuch", "Mehsana", "Morbi", "Porbandar", "Junagadh", "Dwarka", "Gandhinagar",
    "Sagar", "Satna", "Rewa", "Ratlam", "Dewas", "Ujjain", "Khandwa", "Chhindwara", "Katni", "Singrauli",
    "Bilaspur", "Korba", "Rajnandgaon", "Ambikapur",
    # Maharashtra, Goa
    "Ahmednagar", "Satara", "Sangli", "Jalgaon", "Dhule", "Latur", "Akola", "Amravati", "Chandrapur", "Ratnagiri",
    "Lonavala", "Alibaug", "Mahabaleshwar", "Panvel", "Navi Mumbai", "Thane", "Kalyan", "Nanded", "Parbhani",
    "Margao", "Panaji",
    # Karnataka, Kerala, Tamil Nadu, Andhra Pradesh, Telangana
    "Davanagere", "Ballari", "Shivamogga", "Tumakuru", "Udupi", "Hassan", "Chikmagalur", "Coorg", "Bidar",
    "Vijayapura", "Kollam", "Thrissur", "Kannur", "Alappuzha", "Palakkad", "Kottayam", "Munnar", "Kumarakom",
    "Tirunelveli", "Thoothukudi", "Vellore", "Erode", "Salem", "Thanjavur", "Dindigul", "Kanchipuram", "Hosur",
    "Ooty", "Kodaikanal", "Nagercoil", "Karur", "Nellore", "Guntur", "Kakinada", "Rajahmundry", "Kurnool",
    "Anantapur", "Kadapa", "Tirupati", "Ongole", "Eluru", "Karimnagar", "Nizamabad", "Khammam", "Nalgonda",
    # East and North-East
    "Cuttack", "Rourkela", "Berhampur", "Sambalpur", "Puri", "Balasore", "Siliguri", "Durgapur", "Asansol",
    "Kharagpur", "Haldia", "Darjeeling", "Burdwan", "Shillong", "Imphal", "Agartala", "Aizawl", "Kohima",
    "Dimapur", "Itanagar", "Gangtok", "Dibrugarh", "Jorhat", "Silchar", "Tezpur", "Port Blair",
]
