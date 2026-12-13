
const form = document.getElementById("request-form");
const description = document.getElementById("issue-description");

form.addEventListener("submit", function (event) {
    if (description.value.trim() === "") {
        event.preventDefault();
        description.setCustomValidity(
            "Please enter a description of your issue."
        );
        description.reportValidity();
    }
});

description.addEventListener("input", function () {
    description.setCustomValidity("");
});
