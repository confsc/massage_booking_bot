const DEFAULT_WORK_SLOTS = [
  "10:00", "11:00", "12:00", "13:00", "14:00",
  "15:00", "16:00", "17:00", "18:00", "19:00"
];

// Инициализация страницы
document.addEventListener("DOMContentLoaded", () => {
  setupPhoneMask();
  setupBotLinks();
  setupDateAndSlots();
  setupFormHandler();
});

// Клик по строке услуги в прайс-листе
function selectService(serviceName) {
  const select = document.getElementById("serviceSelect");
  if (select) {
    for (let i = 0; i < select.options.length; i++) {
      if (select.options[i].value === serviceName) {
        select.selectedIndex = i;
        break;
      }
    }
  }

  const bookingSection = document.getElementById("booking");
  if (bookingSection) {
    bookingSection.scrollIntoView({ behavior: "smooth" });
  }

  const nameInput = document.getElementById("clientName");
  if (nameInput) {
    setTimeout(() => nameInput.focus(), 500);
  }
}

// Прямые ссылки на бота
function setupBotLinks() {
  if (CONFIG.BOT_USERNAME) {
    const cleanUsername = CONFIG.BOT_USERNAME.replace("@", "");
    const botUrl = `https://t.me/${cleanUsername}`;
    const links = document.querySelectorAll('a[href*="t.me"]');
    links.forEach(link => link.href = botUrl);
  }
}

// Инициализация календаря даты и загрузки свободных слотов
function setupDateAndSlots() {
  const dateInput = document.getElementById("bookingDate");
  if (!dateInput) return;

  const today = new Date();
  const yyyy = today.getFullYear();
  const mm = String(today.getMonth() + 1).padStart(2, "0");
  const dd = String(today.getDate()).padStart(2, "0");
  const todayStr = `${yyyy}-${mm}-${dd}`;

  dateInput.min = todayStr;
  dateInput.value = todayStr;

  loadSlotsForDate(todayStr);

  dateInput.addEventListener("change", () => {
    if (dateInput.value) {
      loadSlotsForDate(dateInput.value);
    }
  });
}

// Загружаем занятые и свободные часы с сервера бота (мгновенно рисуем слоты, затем обновляем занятые)
async function loadSlotsForDate(dateStr) {
  const grid = document.getElementById("timeSlotsGrid");
  const hiddenTime = document.getElementById("bookingTime");
  const hint = document.getElementById("slotsStatusHint");
  if (!grid || !hiddenTime) return;

  hiddenTime.value = "";
  renderSlotButtons(grid, hiddenTime, DEFAULT_WORK_SLOTS, []);
  if (hint) hint.textContent = "(синхронизация...)";

  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 2000);
    const resp = await fetch(`http://localhost:8080/api/slots?date=${encodeURIComponent(dateStr)}`, {
      signal: controller.signal
    });
    clearTimeout(timer);

    if (resp.ok) {
      const data = await resp.json();
      const allSlots = data.all || DEFAULT_WORK_SLOTS;
      const bookedSlots = data.booked || [];
      renderSlotButtons(grid, hiddenTime, allSlots, bookedSlots);

      if (hint) {
        const freeCount = allSlots.filter(s => !bookedSlots.includes(s)).length;
        hint.textContent = freeCount > 0 ? `(свободно ${freeCount} из ${allSlots.length})` : "(мест нет)";
      }
      return;
    }
  } catch (_) {
    // Локальный бот недоступен или таймаут — оставляем стандартные кнопки активными
  }

  if (hint) hint.textContent = "(выберите удобный час)";
}

function renderSlotButtons(grid, hiddenTime, allSlots, bookedSlots) {
  const previousSelected = hiddenTime.value;
  grid.innerHTML = "";

  allSlots.forEach(slot => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "slot-btn";
    btn.textContent = slot;

    const isBooked = bookedSlots.includes(slot);
    if (isBooked) {
      btn.disabled = true;
      btn.title = "Это время уже занято";
      if (previousSelected === slot) {
        hiddenTime.value = "";
      }
    } else {
      if (previousSelected === slot) {
        btn.classList.add("selected");
      }
      btn.addEventListener("click", () => {
        grid.querySelectorAll(".slot-btn").forEach(b => b.classList.remove("selected"));
        btn.classList.add("selected");
        hiddenTime.value = slot;
      });
    }

    grid.appendChild(btn);
  });
}

// Форматирование даты YYYY-MM-DD -> "3 декабря 2026"
function formatDateRu(dateStr) {
  const months = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря"
  ];
  const parts = dateStr.split("-");
  if (parts.length !== 3) return dateStr;
  const year = parts[0];
  const monthIdx = parseInt(parts[1], 10) - 1;
  const day = parseInt(parts[2], 10);
  return `${day} ${months[monthIdx] || ""} ${year}`;
}

// Маска для ввода номера телефона
function setupPhoneMask() {
  const phoneInput = document.getElementById("clientPhone");
  if (!phoneInput) return;

  phoneInput.addEventListener("input", (e) => {
    let value = e.target.value.replace(/\D/g, "");
    if (!value) {
      e.target.value = "";
      return;
    }

    if (value[0] === "9") value = "7" + value;
    if (value[0] === "8") value = "7" + value.substring(1);

    let formatted = "+7 ";
    if (value.length > 1) formatted += "(" + value.substring(1, 4);
    if (value.length >= 5) formatted += ") " + value.substring(4, 7);
    if (value.length >= 8) formatted += "-" + value.substring(7, 9);
    if (value.length >= 10) formatted += "-" + value.substring(9, 11);

    e.target.value = formatted;
  });
}

// Отправка формы
function setupFormHandler() {
  const form = document.getElementById("leadForm");
  const submitBtn = document.getElementById("submitBtn");
  const btnText = document.getElementById("btnText");
  const btnSpinner = document.getElementById("btnSpinner");
  const formSuccess = document.getElementById("formSuccess");
  const formError = document.getElementById("formError");

  if (!form) return;

  form.addEventListener("submit", async (e) => {
    e.preventDefault();

    const name = document.getElementById("clientName").value.trim();
    const phone = document.getElementById("clientPhone").value.trim();
    const service = document.getElementById("serviceSelect").value;
    const bookingDate = document.getElementById("bookingDate").value;
    const bookingTime = document.getElementById("bookingTime").value;

    if (phone.length < 16) {
      alert("Пожалуйста, введите полный номер телефона.");
      return;
    }

    if (!bookingDate) {
      alert("Пожалуйста, выберите дату посещения.");
      return;
    }

    if (!bookingTime) {
      alert("Пожалуйста, выберите свободное время из списка.");
      return;
    }

    submitBtn.disabled = true;
    btnText.style.display = "none";
    btnSpinner.style.display = "inline-block";
    formSuccess.style.display = "none";
    formError.style.display = "none";

    const leadData = {
      name,
      phone,
      service,
      booking_date: bookingDate,
      time: bookingTime,
      date: formatDateRu(bookingDate)
    };

    let sent = false;
    let conflictMsg = "";

    // 1. Отправка через локальный сервер бота
    try {
      const localResp = await fetch("http://localhost:8080/api/lead", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(leadData)
      });

      if (localResp.ok) {
        sent = true;
      } else if (localResp.status === 409) {
        const errData = await localResp.json();
        conflictMsg = errData.message || "Это время уже занято.";
      }
    } catch (_) {
      // Локальный сервер не запущен — пробуем прямой Telegram Bot API
    }

    if (conflictMsg) {
      submitBtn.disabled = false;
      btnText.style.display = "inline";
      btnSpinner.style.display = "none";
      alert(conflictMsg);
      loadSlotsForDate(bookingDate);
      return;
    }

    // 2. Fallback через прямой Telegram API
    if (!sent && CONFIG.BOT_TOKEN && CONFIG.ADMIN_CHAT_ID) {
      const cleanDigits = phone.replace(/\D/g, "");
      const waLink = `https://wa.me/${cleanDigits}`;
      const tgLink = `https://t.me/+${cleanDigits}`;

      const messageText =
        `🔥 <b>НОВАЯ ЗАЯВКА С САЙТА!</b>\n\n` +
        `👤 <b>Клиент:</b> ${name}\n` +
        `📱 <b>Телефон:</b> +${cleanDigits}\n` +
        `💆 <b>Услуга:</b> ${service}\n` +
        `📅 <b>Дата записи:</b> ${formatDateRu(bookingDate)}\n` +
        `⏰ <b>Время:</b> ${bookingTime}`;

      const keyboard = {
        inline_keyboard: [
          [
            { text: "✈️ Telegram", url: tgLink },
            { text: "💬 WhatsApp", url: waLink }
          ],
          [
            { text: "✅ Взял в работу", callback_data: `lead:claim:${Date.now()}` }
          ]
        ]
      };

      try {
        const tgResp = await fetch(`https://api.telegram.org/bot${CONFIG.BOT_TOKEN}/sendMessage`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            chat_id: CONFIG.ADMIN_CHAT_ID,
            text: messageText,
            parse_mode: "HTML",
            reply_markup: keyboard
          })
        });
        if (tgResp.ok) sent = true;
      } catch (err) {
        console.error("Ошибка отправки в Telegram:", err);
      }
    }

    submitBtn.disabled = false;
    btnText.style.display = "inline";
    btnSpinner.style.display = "none";

    const localLeads = JSON.parse(localStorage.getItem("massage_leads") || "[]");
    localLeads.push(leadData);
    localStorage.setItem("massage_leads", JSON.stringify(localLeads));

    formSuccess.style.display = "block";
    document.getElementById("clientName").value = "";
    document.getElementById("clientPhone").value = "";
    loadSlotsForDate(bookingDate);
    formSuccess.scrollIntoView({ behavior: "smooth" });
  });
}
