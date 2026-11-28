// Инициализация страницы
document.addEventListener("DOMContentLoaded", () => {
  setupPhoneMask();
  setupBotLinks();
  setupFormHandler();
});

// Клик по карточке услуги в каталоге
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

  // Плавный скролл к форме
  const bookingSection = document.getElementById("booking");
  if (bookingSection) {
    bookingSection.scrollIntoView({ behavior: "smooth" });
  }

  // Фокус на поле имени
  const nameInput = document.getElementById("clientName");
  if (nameInput) {
    setTimeout(() => nameInput.focus(), 500);
  }
}

// Настройка прямых ссылок на бота
function setupBotLinks() {
  if (CONFIG.BOT_USERNAME) {
    const cleanUsername = CONFIG.BOT_USERNAME.replace("@", "");
    const botUrl = `https://t.me/${cleanUsername}`;
    const links = document.querySelectorAll('a[href*="t.me"]');
    links.forEach(link => link.href = botUrl);
  }
}

// Маска для ввода номера телефона (+7 ...)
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
    if (value.length > 1) {
      formatted += "(" + value.substring(1, 4);
    }
    if (value.length >= 5) {
      formatted += ") " + value.substring(4, 7);
    }
    if (value.length >= 8) {
      formatted += "-" + value.substring(7, 9);
    }
    if (value.length >= 10) {
      formatted += "-" + value.substring(9, 11);
    }

    e.target.value = formatted;
  });
}

// Обработка отправки формы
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
    const time = document.getElementById("preferredTime").value.trim() || "Уточнить при звонке";

    if (phone.length < 16) {
      alert("Пожалуйста, введите полный номер телефона.");
      return;
    }

    // Включаем спиннер
    submitBtn.disabled = true;
    btnText.style.display = "none";
    btnSpinner.style.display = "inline-block";
    formSuccess.style.display = "none";
    formError.style.display = "none";

    const now = new Date();
    const dateFormatted = now.toLocaleString("ru-RU", {
      day: "numeric",
      month: "long",
      hour: "2-digit",
      minute: "2-digit"
    });

    const leadData = {
      name,
      phone,
      service,
      time,
      date: dateFormatted
    };

    let sent = false;

    // 1. Попытка отправить через локальный сервер бота (если запущен)
    try {
      const localResp = await fetch("http://localhost:8080/api/lead", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(leadData)
      });
      if (localResp.ok) {
        sent = true;
      }
    } catch (_) {
      // Локальный сервер не запущен — переходим к прямому Telegram API
    }

    // 2. Если не ушло локально, отправляем напрямую через Telegram Bot API
    if (!sent && CONFIG.BOT_TOKEN && CONFIG.ADMIN_CHAT_ID) {
      const cleanPhone = phone.replace(/[^\d+]/g, "");
      const waLink = `https://wa.me/${cleanPhone.replace("+", "")}`;
      const telLink = `tel:${cleanPhone}`;

      const messageText = 
        `🔥 <b>НОВАЯ ЗАЯВКА С САЙТА!</b>\n\n` +
        `👤 <b>Клиент:</b> ${name}\n` +
        `📱 <b>Телефон:</b> <code>${phone}</code>\n` +
        `💆 <b>Услуга:</b> ${service}\n` +
        `🕒 <b>Время:</b> ${time}\n` +
        `📅 <b>Дата заявки:</b> ${dateFormatted}`;

      const keyboard = {
        inline_keyboard: [
          [
            { text: "📞 Позвонить", url: telLink },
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

        if (tgResp.ok) {
          sent = true;
        }
      } catch (err) {
        console.error("Ошибка отправки в Telegram:", err);
      }
    }

    // Возвращаем кнопку в исходное состояние
    submitBtn.disabled = false;
    btnText.style.display = "inline";
    btnSpinner.style.display = "none";

    // Сохраняем локально в историю браузера (чтобы заявка не потерялась ни в коем случае)
    const localLeads = JSON.parse(localStorage.getItem("massage_leads") || "[]");
    localLeads.push(leadData);
    localStorage.setItem("massage_leads", JSON.stringify(localLeads));

    // Показываем статус успеха
    formSuccess.style.display = "block";
    form.reset();

    // Плавно скроллим к сообщению об успехе
    formSuccess.scrollIntoView({ behavior: "smooth" });
  });
}
